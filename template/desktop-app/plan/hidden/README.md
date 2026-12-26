# Hidden checks

`plan/acceptance` holds the visible expectations, which use the sample data. `plan/hidden` holds a second set:
`data.json` with other invented records, and one file per screen with the rules of its specification and the
values they must give for that data. The test `AcceptanceTest.RulesHoldForHiddenData` runs them for every built screen.

`services` holds more worked examples for each backend service in `plan/services`. The test programs of the modules run a second time
with this folder (`domain_hidden`), and a failure names only the rule.

- The local model must never see `plan/hidden`. A failure names only the rule, never the data or the expected value.
- To see the details by hand, set `APP_SHOW_HIDDEN=1` and start `app_app_test`. Never set it in the build program.
- A new screen needs its own file here. `EveryScreenHasItsChecks` fails without it.
- A change in a specification may need a change here. A failing screen is no reason to change these files.
- All records are invented. They hold nothing from the private folders.
