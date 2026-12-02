# kiradulu-status

Small status file read by kiradulu.net.

- `rules.json` tells the legal fees and refinancing calculators when the legal fee and stamp duty rules were last checked.
- A daily scheduled check updates `checked` only when nothing has changed that affects the calculators. If something has changed, it leaves the date alone, sets `status` to `review` and describes the change in `pending`, so the calculator can be updated first.

Please don't rename this repository or the file: the website reads
https://raw.githubusercontent.com/wenyew88-rgb/kiradulu-status/main/rules.json
