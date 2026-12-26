#!/usr/bin/env bash
# The checks that GitHub runs after a push. .github/workflows/quality.yml only prepares a computer and calls this file,
# so a check can be changed here without touching the workflow.
#
#   bash ci/check.sh windows    build with warnings as errors, all tests, qmllint
#   bash ci/check.sh memory     all tests with leak, memory and undefined behaviour detection (Linux)
#   bash ci/check.sh coverage   all tests, then at least 90% of the lines must be covered (Linux)
#   bash ci/check.sh analysis   clang-format and clang-tidy (Linux)
#   bash ci/check.sh tools      tests of the programs that work with the local model (needs only Python)
#
# The rules behind them are in docs/PRODUCT.md.
set -euo pipefail
cd "$(dirname "$0")/.."

LEAST_COVERAGE=90
export QT_QPA_PLATFORM=offscreen

# Builds one preset. Compiled files are reused when ccache is installed.
build() {
    local cache=()
    if command -v ccache >/dev/null; then cache=(-DCMAKE_CXX_COMPILER_LAUNCHER=ccache); fi
    cmake --preset "$1" -DCMAKE_EXPORT_COMPILE_COMMANDS=ON "${cache[@]}"
    cmake --build --preset "$1"
}

windows() {
    # The log shows which versions were used, because GitHub always installs the newest ones.
    if command -v pacman >/dev/null; then pacman -Q | grep -E 'ucrt-x86_64-(gcc|cmake|ninja|gtest|qt6-[a-z]+) '; fi
    build strict
    ctest --preset strict
    pages strict
}

# qmllint for every page of the app. Any warning fails the check.
pages() {
    local output
    compgen -G 'libs/*/qml/*.qml' >/dev/null || compgen -G 'screens/*/qml/*.qml' >/dev/null || return 0
    output=$(cmake --build --preset "$1" --target all_qmllint 2>&1) || { echo "$output"; return 1; }
    echo "$output"
    if grep -qE '^(Warning|Error): ' <<<"$output"; then
        echo 'qmllint reported problems in the pages.'
        return 1
    fi
}

memory() {
    build sanitize
    # The first problem ends a test program, so that no finding passes unnoticed.
    export ASAN_OPTIONS=detect_leaks=1:halt_on_error=1
    export UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1
    export LSAN_OPTIONS="suppressions=$PWD/tests/support/known-qt-leaks.txt"
    ctest --preset sanitize
}

# All services share one backend thread (docs/ARCHITECTURE.md). Only the files named here may start or change a thread.
one_thread() {
    local allowed='^libs/ui/src/(Workspace\.cpp|Backend\.[ch]pp):' found
    found=$(grep -rnE 'QThread|QtConcurrent|std::j?thread|std::async|moveToThread' \
        --include='*.cpp' --include='*.hpp' libs/*/include libs/*/src screens/*/src apps | grep -vE "$allowed" || true)
    if [[ -n $found ]]; then
        echo "$found"
        echo 'These files start or change a thread. Use the backend thread, see docs/ARCHITECTURE.md.'
        return 1
    fi
}

# The usual LCOV report from the data of gcov, with lines, functions and branches. The PC takes it from these lines of the
# log and puts it into the folder "coverage" (workflow/kit/coverage_page.py).
report() {
    local data=build/lcov html=build/lcov/coverage
    if ! command -v genhtml >/dev/null && [[ -n ${GITHUB_ACTIONS:-} ]]; then
        sudo apt-get install -y -qq --no-install-recommends lcov libjson-xs-perl >/dev/null
    fi
    rm -rf "$data" && mkdir -p "$data" &&
        lcov --capture --quiet --directory build/coverage --base-directory . --gcov-tool "${GCOV:-gcov}" --parallel "$(nproc)" \
            --include "$PWD/libs/*/src/*" --include "$PWD/screens/*/src/*" --rc branch_coverage=1 \
            --ignore-errors mismatch,inconsistent,unused,gcov --output-file "$data/app.info" >"$data/lcov.log" 2>&1 &&
        genhtml "$data/app.info" --quiet --branch-coverage --legend --demangle-cpp --prefix "$PWD" \
            --title "__APP_NAME__ ${GITHUB_SHA:0:7}" --output-directory "$html" >>"$data/lcov.log" 2>&1 &&
        tar --sort=name -C "$data" -cf - coverage | gzip -9n | base64 -w 900 | sed 's/^/coverage-data: /' ||
        { tail -n 20 "$data/lcov.log"; return 1; }
}

coverage() {
    build coverage
    ctest --preset coverage
    local passed=0
    gcovr --gcov-executable "${GCOV:-gcov}" -r . --filter 'libs/.*/src/' --filter 'screens/.*/src/' \
        --fail-under-line "$LEAST_COVERAGE" --txt build/coverage.txt build/coverage || passed=1
    # The report is for reading. The limit above decides, so a problem here does not fail the check.
    report || echo 'The LCOV report was not made.'
    # The table also appears on the summary page of the run.
    { echo '```'; cat build/coverage.txt; echo '```'; } | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
    return "$passed"
}

analysis() {
    local passed=0
    one_thread || passed=1
    mapfile -t places < <(ls -d libs screens apps tests tools 2>/dev/null)
    find "${places[@]}" \( -name '*.cpp' -o -name '*.hpp' \) -print0 |
        xargs -0 clang-format --dry-run -Werror || passed=1
    # clang-tidy needs the files that Qt generates, so the app is built first.
    build strict
    find "${places[@]}" \( -path '*/src/*.cpp' -o -path 'tools/*' -name '*.cpp' ! -name '*Test.cpp' \) -print0 |
        xargs -0 -P "$(nproc)" -n 1 clang-tidy --quiet -p build/strict || passed=1
    return "$passed"
}

tools() {
    local passed=0 file
    for file in ../workflow/tests/test_*.py; do
        echo "== $(basename "$file")"
        python3 -B "$file" || passed=1
    done
    return "$passed"
}

case "${1:-}" in
    windows | memory | coverage | analysis | tools) "$1" ;;
    *) echo 'Use: bash ci/check.sh windows, memory, coverage, analysis or tools' >&2; exit 2 ;;
esac
