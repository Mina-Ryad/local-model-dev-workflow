# Percent

Module `domain`, header `Percent.hpp`. Progress is shown in whole percent.

Examples: `libs/domain/tests/data/percent.json`. Their result is the percent, or `null` for no value.

1. `whole` is 0 or negative, `part` is negative, or `part` is larger than `whole`: no value.
2. `part` equals `whole`: 100.
3. Otherwise `part` of `whole` in percent, rounded to a whole number. A half is rounded up. The result is at most 99, so that 100 always means finished.

The function gives the right answer for every `qint64`, also for the largest.
