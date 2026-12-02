#!/usr/bin/env python3
"""Daily rules watch for kiradulu.net.

Runs on GitHub Actions every morning (no Claude needed). It looks for news of changes to:
  - the Solicitors' Remuneration Order (lawyers' scale fees), and
  - stamp duty on homes (rates, exemption orders, the Finance Bill / Act that carries Budget 2027).

What it does with rules.json (the file the website reads):
  - Nothing new found, every source reached  -> "checked" becomes today's date.
  - Something new found                     -> date stays put, status "review", and a GitHub issue
                                               lists the links (GitHub emails the repo owner).
  - A source couldn't be reached            -> date stays put; tries again tomorrow.
  - Close the issue once you've looked       -> the date starts moving again on the next run.
  - If the date was already set today (for example by Claude's own daily check), it does nothing.

Only the Python standard library is used, so there is nothing to install or keep updated.
"""
import datetime
import email.utils
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, "rules.json")
STATE = os.path.join(ROOT, "watch", "state.json")
MYT = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime.now(MYT)
TODAY = NOW.date().isoformat()
REPO = os.environ.get("REPO", "")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
TEST = os.environ.get("TEST_RUN", "").lower() == "true"
LABEL = "rules-watch"
SITE_DATE = lambda iso: datetime.date.fromisoformat(iso).strftime("%-d %b %Y")

# Google News searches, limited to Malaysia and the last 14 days. Each has its own headline test, so only
# headlines that report an actual change count (a new fee order, a gazetted exemption, the Finance Bill
# clearing the Dewan Negara...). Everyday explainers and promotions don't hold the date.
FEEDS = [
    ("Lawyers' fee rules (English)",
     '"Solicitors\' Remuneration" OR "Solicitors Remuneration Order" OR "conveyancing fees" Malaysia',
     "en", r"remuneration|conveyanc|scale fee|legal fees? (hike|increase|rise|up)"),
    ("Lawyers' fee rules (Malay)",
     '"Saraan Peguam Cara" OR ("fi guaman" hartanah)',
     "ms", r"saraan peguam|fi guaman"),
    ("Stamp duty changes (English)",
     '"stamp duty" (gazette OR gazetted OR "exemption order" OR "takes effect" OR "in force") (home OR house OR property OR residential) Malaysia',
     "en", r"stamp dut.*(gazett|order|in force|takes effect|effective|now law|hike|increase|raise|new rate)|(gazett|order|in force|takes effect|effective|hike|increase|raise|new rate).*stamp dut"),
    ("Stamp duty changes (Malay)",
     '"duti setem" (warta OR diwartakan OR perintah OR "berkuat kuasa") (rumah OR hartanah OR kediaman)',
     "ms", r"duti setem.*(warta|perintah|berkuat kuasa|naik|kenaikan|baharu)|(warta|perintah|berkuat kuasa|naik|kenaikan|baharu).*duti setem"),
    ("Finance Bill / Act 2026",
     '("Finance Bill 2026" OR "Finance Act 2026" OR "Rang Undang-Undang Kewangan 2026" OR "Akta Kewangan 2026") ("Dewan Negara" OR "royal assent" OR gazette OR gazetted OR perkenan OR diwartakan) Malaysia',
     "en", r"(finance (bill|act)|kewangan).*(dewan negara|royal assent|perkenan|gazett|warta)|(dewan negara|royal assent|perkenan|gazett|warta).*(finance (bill|act)|kewangan)"),
]
# Never count these: other countries, and stamp duty on things other than homes.
IGNORE = re.compile(
    r"\b(kenya|pakistan|uganda|nigeria|ghana|zambia|tanzania|india|philippines|singapore|indonesia|ireland|hmrc|house of commons)\b|"
    r"purchase order|quotation|sebut harga|pesanan belian|\bshares?\b|saham|insurance|insurans|tenancy|sewa|"
    r"free (stamp|legal|spa|mot)|percuma|new launch|pelancaran|promo|rebate|giveaway|cashback",
    re.I,
)


def log(msg):
    print(msg, flush=True)


def notice(title, msg):
    # Shows up as a note on the run in GitHub's Actions tab.
    msg = msg.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print("::notice title=%s::%s" % (title.replace(",", " ").replace(":", " "), msg), flush=True)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def github(method, path, body=None):
    if not (TOKEN and REPO):
        raise RuntimeError("No GitHub token")
    req = urllib.request.Request(
        "https://api.github.com/repos/%s%s" % (REPO, path),
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": "Bearer " + TOKEN, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "kiradulu-rules-watch"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        raw = res.read()
        return json.loads(raw) if raw else None


def open_issue_exists():
    """Number of the open rules-watch issue, or None."""
    issues = github("GET", "/issues?state=open&labels=%s&per_page=5" % LABEL)
    for i in issues or []:
        if "pull_request" not in i:
            return i.get("number") or True
    return None


def comment(number, body):
    github("POST", "/issues/%s/comments" % number, {"body": body})


def open_issue(title, body):
    try:
        github("POST", "/labels", {"name": LABEL, "color": "F4B63F", "description": "Daily rules watch for kiradulu.net"})
    except urllib.error.HTTPError:
        pass  # label already exists
    github("POST", "/issues", {"title": title, "body": body, "labels": [LABEL]})


def fetch(query, lang):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": query + " when:14d",
        "hl": "en-MY" if lang == "en" else "ms",
        "gl": "MY",
        "ceid": "MY:en" if lang == "en" else "MY:ms",
    })
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kiradulu-rules-watch)"})
    with urllib.request.urlopen(req, timeout=30) as res:
        root = ET.fromstring(res.read())
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or link).strip()
        try:
            when = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
            if when.tzinfo is None:
                when = when.replace(tzinfo=datetime.timezone.utc)
        except (TypeError, ValueError):
            when = None
        items.append({"title": title, "link": link, "id": guid, "when": when})
    return items


def main():
    rules = load(RULES, {"checked": "2026-12-02", "status": "ok", "summary": "", "pending": ""})
    state = load(STATE, {"last_run": "2026-12-02T09:00:00+08:00", "seen": []})
    since = datetime.datetime.fromisoformat(state.get("last_run") or "2026-12-02T09:00:00+08:00")
    seen = set(state.get("seen") or [])

    # 1. Already checked today (for example by Claude's own check): nothing to do.
    if not TEST and rules.get("checked") == TODAY and rules.get("status") == "ok":
        log("Already checked today (%s). Nothing to do." % TODAY)
        state["last_run"] = NOW.isoformat(timespec="seconds")
        save(STATE, state)
        return

    # 2. Something is waiting for review: hold the date until the issue is closed.
    if not TEST and rules.get("status") == "review":
        if open_issue_exists():
            log("Waiting for the open rules-watch issue to be closed. Date stays at %s." % rules.get("checked"))
            state["last_run"] = NOW.isoformat(timespec="seconds")
            save(STATE, state)
            return
        if not state.get("issue_opened_for") == rules.get("pending"):
            # Flagged by someone else (for example Claude's check) with no issue yet: open one so it gets seen.
            open_issue(
                "Rules check: a change needs a look (kiradulu.net date held at %s)" % SITE_DATE(rules.get("checked")),
                "The daily rules check found something that may change the legal fee or stamp duty rules:\n\n"
                + (rules.get("pending") or "(no details)")
                + "\n\nThe **Rules checked** date on kiradulu.net stays at **%s** until this is dealt with.\n\n" % SITE_DATE(rules.get("checked"))
                + "**What to do:** if it doesn't affect the calculator, just **close this issue** and the date starts moving again tomorrow. "
                  "If it does, the calculator needs updating first.",
            )
            state["issue_opened_for"] = rules.get("pending")
            state["last_run"] = NOW.isoformat(timespec="seconds")
            save(STATE, state)
            log("Opened an issue for the pending review.")
            return
        # The issue was closed: carry on with a normal check from here.
        log("Review issue closed. Resuming the daily check.")
        rules["status"], rules["pending"] = "ok", ""
        state.pop("issue_opened_for", None)

    # 3. Look for news.
    found, failed, counts = [], [], []
    # A headline counts if it passes any search's headline test, whichever search it turned up in.
    tests = [re.compile(m, re.I) for _, _, _, m in FEEDS]
    counts_change = lambda title: any(t.search(title) for t in tests) and not IGNORE.search(title)
    for name, query, lang, must in FEEDS:
        try:
            items = fetch(query, lang)
        except Exception as e:  # network trouble, blocked, bad XML...
            failed.append("%s (%s)" % (name, type(e).__name__))
            continue
        counts.append("%s: %d" % (name, len(items)))
        for it in items:
            if TEST:
                if len(found) < 12 and counts_change(it["title"]) and it["id"] not in {f["id"] for f in found}:
                    found.append(dict(it, feed=name))
                continue
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            if it["when"] and it["when"] <= since:
                continue
            if counts_change(it["title"]):
                found.append(dict(it, feed=name))

    if TEST:
        notice("Sources reached", "; ".join(counts) or "none")
        if failed:
            notice("Sources not reached", "; ".join(failed))
        notice("Would flag (last 14 days, ignoring what has been seen)",
               "\n".join("%s | %s" % (f["when"].astimezone(MYT).strftime("%d %b") if f["when"] else "?", f["title"]) for f in found) or "nothing")
        log("Test run only: rules.json not changed.")
        return

    state["seen"] = sorted(seen)[-800:]
    state["last_run"] = NOW.isoformat(timespec="seconds")

    if failed:
        log("Could not reach: " + "; ".join(failed) + ". Date stays at %s." % rules.get("checked"))
        rules["summary"] = "Automatic watch on %s could not reach every news source, so the date was not moved." % TODAY
        old = (NOW.date() - datetime.date.fromisoformat(rules.get("checked"))).days
        if old >= 5 and not open_issue_exists():
            open_issue(
                "Rules watch: can't reach its news sources (date held at %s)" % SITE_DATE(rules.get("checked")),
                "For a few days the daily rules watch couldn't reach: " + "; ".join(failed)
                + ".\n\nThe **Rules checked** date on kiradulu.net is held at **%s** until it gets through. " % SITE_DATE(rules.get("checked"))
                + "This usually sorts itself out. Close this issue once the date is moving again.",
            )
        save(RULES, rules)
        save(STATE, state)
        return

    if found:
        lines = ["- [%s](%s) (%s, %s)" % (f["title"], f["link"], f["feed"],
                 f["when"].astimezone(MYT).strftime("%-d %b %Y") if f["when"] else "date unknown") for f in found[:15]]
        rules["status"] = "review"
        rules["pending"] = "News that may mean a rule change: " + "; ".join(f["title"] for f in found[:5])
        rules["summary"] = "Automatic watch on %s found news that may affect the rules; the date is held until it's reviewed." % TODAY
        state["issue_opened_for"] = rules["pending"]
        existing = open_issue_exists()
        if existing and existing is not True:
            comment(existing, "More news turned up that might mean a rule change:\n\n" + "\n".join(lines)
                    + "\n\nThe date stays at **%s** until this issue is closed." % SITE_DATE(rules.get("checked")))
        elif not existing:
            open_issue(
                "Rules watch: news to check (kiradulu.net date held at %s)" % SITE_DATE(rules.get("checked")),
                "The daily rules watch spotted news that **might** mean the legal fee or stamp duty rules have changed:\n\n"
                + "\n".join(lines)
                + "\n\nThe **Rules checked** date on kiradulu.net stays at **%s** until this is looked at.\n\n" % SITE_DATE(rules.get("checked"))
                + "**What to do**\n"
                  "- Read the links. Most are just news or explainers.\n"
                  "- If none of them change the lawyers' scale fees, the stamp duty rates or the first-home exemption: **close this issue**. The date starts moving again tomorrow.\n"
                  "- If one does: the calculator needs updating before you close this.",
            )
        log("Found %d item(s); flagged them on GitHub and held the date." % len(found))
    else:
        rules.update({
            "checked": TODAY, "status": "ok", "pending": "",
            "summary": "Automatic watch on %s: no news of changes to the lawyers' fee rules or home stamp duty." % TODAY,
        })
        log("Nothing new. Date moved to %s." % TODAY)

    save(RULES, rules)
    save(STATE, state)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        # Never break the website: leave rules.json as it was and report the problem on the run.
        print("::error title=Rules watch failed::%s: %s" % (type(e).__name__, e), flush=True)
        sys.exit(1)
