# Open Law Ukraine 3.0
System architect: Vadym Tsinderhoz. Independent implementation pilot • 31 December 2026.

## Быстрый старт

Откройте **START.html** в браузере. Это сохранённый результат контрольного запуска, он не обновляется сам. Поиск по фамилии расположен в раскрывающемся блоке поимённого голосования. Автоматический сбор выполняет Python, а не HTML. Для работы в сети нужен компьютер или сервер с Python 3.10+ и доступом к официальным сайтам Рады. Платные API и установка пакетов не требуются.

1. Распакуйте архив полностью. Откройте терминал в каталоге OLU3.
2. Выполните `python3 runner.py demo` для локального расчёта или `python3 runner.py live --watch` для наблюдения. В Windows используйте `py -3` вместо `python3` или запустите Monitor-Windows.cmd. В macOS можно запустить `sh Monitor.command`.
3. После первого цикла откройте out/live/index.html или out/demo/index.html соответственно. Перезагрузите страницу после обновления. Проверяйте время, состояние, окно регистрации и пометку о происхождении голосования. Для остановки нажмите Ctrl+C.
4. Для автоматического запуска после перезагрузки используйте один из двух серверных вариантов ниже. Они не активируются при скачивании. Не запускайте несколько процессов для одного каталога.

Сбор начинается сразу, затем повторяется через час после завершения предыдущего цикла. Первый запуск создаёт базу сравнения. Отметки NEW и REVISED сохраняются локально. Портал может работать медленно. При сбое автоматически повторится следующий цикл. Результаты конкретной стадии могут отсутствовать. Проекты обращений и петиций никто не отправляет.

## Scope of the runnable pilot

The archive implements a restricted case of the five financial and civic modules in the accompanying architecture. The initial comparison is H1 2025 versus H1 2026. Data attribution goes to the Verkhovna Rada of Ukraine and its Rules Committee. The original source links, observation hashes and historical roll call are in fixtures/reference.json. Every computed indicator is independent analysis. No government endorsement is implied.

* M1 connects the Article 55 description in the committee report to a named final **whole budget** vote. It has no evidence of any member's personal receipt or position on that clause. The fixed 395-row vote has been reconciled against all nine group totals. Archive fallback is labelled.
* M2 compares aggregate nominal cash reimbursements. Extrapolations multiply the six-month difference by 2 and 6. They are illustrative only.
* M3 examines the Rada registration window and first committee index page, using literal Ukrainian subject terms. Up to six matching registration cards are checked in source order. This can miss late amendments, titles without keywords and bills outside the window. No agenda integration or guaranteed warning before a vote. There are no external notifications.
* M4 matches the plan and cash for programme 0111010, code 2730. A reimbursement component has no separate plan here. No assessment of final service outcomes is made.
* M5 creates four editable-by-copying Ukrainian drafts based on the financial case. Check facts, procedure, identity and recipient before any use. No remote filing or external communication.
* The full national data platform, generic authority mapping, legal AI, official messaging and state submission obligations remain design requirements. This SQLite pilot is a local tool. Do not expose its state directory as a public web server.

## Local engineering commands

```sh
python3 -m unittest discover -s tests -v
python3 runner.py demo
python3 runner.py live
python3 runner.py live --watch --interval 3600
```

Only the final command runs continuously. The minimum live wait is 900 seconds. Use `--root /path/to/private/state` to change the output root. Paths below it use separate demo and live directories. The database is local SQLite. The event history covers first captures, changes of flagged items and revisions of prior items. A record leaving the rolling list is not treated as withdrawn. Recheck old bills manually. A later source with a changed format can suspend a cycle until the parser is reviewed.

## Option A • Linux server with systemd

Review ops/install.sh and the two unit files on a dedicated machine. Use `sudo sh ops/install.sh` from the package root. The script refuses existing installation targets. It installs files into /opt/olu3, registers a service and timer, enables the timer and starts the first check. The timer runs at boot and hourly with jitter. Outputs belong to the service under /var/lib/olu3/live. Use an authorised operator account to copy the HTML to a private readable location. Confirm status with the commands below.

```sh
systemctl list-timers olu3.timer
journalctl -u olu3.service -n 40
sudo cat /var/lib/olu3/live/status.json
sudo systemctl disable --now olu3.timer
```

The last command stops future runs. To stop an active cycle use `sudo systemctl stop olu3.service`. Preserve the state directory when updating code. Review any existing service before replacement. Confirm the schedule and output after a real reboot on the target machine.

## Option B • Docker Compose

Install Docker with Compose on a host with permitted image registry access. From this directory use:

```sh
docker compose up -d --build
docker compose logs --tail 30 monitor
docker compose cp monitor:/state/live/index.html ./current.html
docker compose stop
```

The last command stops the service. Start it again with `docker compose start`. The named volume stores the history. Wait for a successful cycle before copying the file. The container has no inbound web port. Establish your own tested image pin and update policy before production use.

## Source and failure policy

The URL allowlist covers the registration page, linked numeric bill cards, the Rules Committee index and numeric decisions, and vote 33425. Transport errors may use the labelled saved ballot. A contradictory tally must block processing. Add future H1 reports only after verifying the reporting dimensions. The pilot discovers narrowly matching new H1 titles on the committee index and preserves previously discovered report URLs. Source HTML changes require parser maintenance. Confirm source usage policies and lawful retention before scheduled operation.

Each local run writes status.json, report.json and index.html. A DEGRADED status means the last financial report may be old. An unavailable source is never evidence of a zero value. STALE_WINDOW concerns the bill-list date. OK denotes successful processing, with vote provenance and stage availability reported separately. Check timestamps even if status was OK. A stopped process cannot update its own status. Each file is replaced independently. If interrupted after a database commit, repeat the cycle to rebuild the report. Source bytes in live/evidence are deduplicated by digest. Back up the state directory, monitor disk usage and apply a lawful retention policy. The software does not prune historical files.

## Verification

The supplied test output covers local Python cases. The example report was captured with six stage checks and an archived ballot after a temporary network failure. The preserved HTML snapshot reproduces that output. A demo rebuild uses the smaller offline reference and therefore omits the live bill-card stage checks. The live process may produce different results as official pages change. Linux unit files have been syntax checked. Container deployment and OS boot behaviour must be tested separately on the receiving host.
