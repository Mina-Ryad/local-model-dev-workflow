"""Decides which model-written files may be saved, compiled and run.

A screen only needs Qt's data and list classes, so everything else is refused by name: files,
processes, network, settings, native libraries and macros that could hide them. Each kind of
backend code has its own profile, and the rules of the app get by with even less. This is a filter
for mistakes and copied habits. It is not a sandbox against a determined attacker.
"""
import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import HELPERS                                      # noqa: E402

STD = set('algorithm array chrono cmath compare concepts cstddef cstdint expected functional iterator limits map memory '
          'numeric optional ranges set span string string_view tuple type_traits unordered_map unordered_set utility '
          'variant vector'.split())
QT = set('QAbstractItemModelTester QAbstractListModel QAbstractTableModel QCollator QColor QDate QDateTime QHash QList '
         'QLocale QMap QMetaType QModelIndex QObject QPointer QRegularExpression QSet QSignalSpy '
         'QSortFilterProxyModel QString QStringList QStringView QTest QTime QUrl QVariant QVariantList QVariantMap '
         'QTemporaryDir'.split())
OTHER = {'gtest/gtest.h', 'gmock/gmock.h', 'QtQml/qqmlregistration.h'}
CPP_BANNED = re.compile(
    r'\b(?:QProcess|QFile\w*|QDir\w*|QSaveFile|QNetwork\w*|QTcp\w*|QUdp\w*|QLocal(?:Socket|Server)\w*|QSettings|QLibrary|'
    r'QPluginLoader|QDesktopServices|QJSEngine|QQmlEngine|QQmlComponent|QClipboard|QSql\w*|FileSource|system|popen|_popen|'
    r'exec[lv]\w*|fork|ShellExecute\w*|CreateProcess\w*|WinExec|LoadLibrary\w*|GetProcAddress|fopen|freopen|[io]?fstream|'
    r'filesystem|getenv|setenv|qputenv|qgetenv|asm|__asm\w*|reinterpret_cast|const_cast|dlopen|abort|exit|quick_exit|'
    r'GTEST_SKIP|QSKIP|DISABLED_\w+)\b')
# Qt 6.12 joins a QString and a plain u"..." with +, Qt 6.4 on GitHub does not know this.
JOINED = re.compile(r'\+\s*u"(?:\\.|[^"\\\n])*"(?!\w)|\bu"(?:\\.|[^"\\\n])*"\s*\+(?!\+)')
POINTLESS = re.compile(r'\b(?:EXPECT|ASSERT)_TRUE\s*\(\s*true\s*\)|\b(?:EXPECT|ASSERT)_FALSE\s*\(\s*false\s*\)|\bSUCCEED\s*\(|'
                       r'\bverify\s*\(\s*true\s*[,)]')
CASES = re.compile(r'\bTEST(?:_F|_P)?\s*\(|\bfunction\s+test_\w+(?<!_data)\s*\(')
CHECKS = re.compile(r'\b(?:EXPECT|ASSERT)_\w+\s*\(|\b(?:compare|fuzzyCompare|verify|tryCompare|tryVerify)\s*\(')
SWAPS = ((' == ', ' != '), (' != ', ' == '), (' && ', ' || '), (' || ', ' && '), (' >= ', ' < '), (' <= ', ' > '), (' < ', ' >= '),
         (' > ', ' <= '), ('if (!', 'if ('), ('return true;', 'return false;'), ('return false;', 'return true;'))
# Text that looks like HTML would be shown as HTML and could load pictures from the network.
MARKUP = re.compile(r'\b(?:Text(?:Edit)?|Label)\.(?:Auto|Rich|Styled|Markdown)Text\b')
QML_IMPORTS = {'QtQuick', 'QtQuick.Controls', 'QtQuick.Controls.Basic', 'QtQuick.Layouts', 'QtQuick.Templates', 'QtQml',
               'QtTest', 'App.Ui'}
QML_BANNED = re.compile(r'XMLHttpRequest|WebSocket|openUrlExternally|createQmlObject|createComponent|Qt\.include|Qt\.quit|'
                        r'Qt\.exit|\beval\b|\bFunction\s*\(|LocalStorage|\bskip\s*\(|(?:file|https?|qrc|data):')



class Profile(NamedTuple):
    """What one kind of code may consist of and use. NAME stands for the name of the task."""
    paths: str              # The only files the model may write.
    headers: set
    own: str                # Headers of the app.
    helpers: set = frozenset()
    banned: re.Pattern | None = None
    why: str = ''           # Told to the model with each banned word.
    lines: int = 0          # Longest file and longest function. 0 means no limit.
    function: int = 0
    words: re.Pattern | None = None   # Banned inside texts too, such as commands for the database.


# Rules calculate. They get everything handed in, so the same input always gives the same result.
RULES_QT = set('QByteArray QByteArrayView QChar QCollator QDate QDateTime QHash QLatin1String QLatin1StringView QList QLocale QMap '
               'QMultiHash QMultiMap QRegularExpression QRegularExpressionMatch QSet QString QStringBuilder QStringList '
               'QStringMatcher QStringTokenizer QStringView QTime QTimeZone QUrl QVarLengthArray'.split())
RULES_BANNED = re.compile(r'\b(?:QThread\w*|QTimer|QObject|QCoreApplication|QEventLoop|QFuture\w*|QtConcurrent|QStandardPaths|QRandomGenerator|'
                          r'thread|mutex|async|currentDate\w*|currentTime|currentMSecs\w*|currentSecs\w*|systemTimeZone\w*|system_clock|steady_clock|rand|'
                          r'random_device|qDebug|qWarning|qInfo|cout|cerr|printf|APP_\w+)\b')
# The data store works with sealed content in memory. Only Database touches the file, and only the caller chooses the path.
STORAGE_BANNED = re.compile(RULES_BANNED.pattern + r'|\b(?:sqlite3\w*|EVP_\w+|RAND_\w+|Database::open|accountProtector)\b')
SQL_BANNED = re.compile(r'\b(?:PRAGMA|ATTACH|DETACH|VACUUM|load_extension|writable_schema|DROP|ALTER)\b', re.I)
OWN_FILES = r'src/NAME(?:[A-Z]\w*)?\.cpp|src/NAME[A-Z]\w*\.hpp|tests/NAME(?:Own|Spec)Test\.cpp'
PROFILES = dict(
    # A screen consists of its model, its page, optional parts and its tests.
    screen=Profile(r'src/NAME[A-Z]\w*\.(?:hpp|cpp)|qml/[A-Z]\w*\.qml|tests/NAMEModelTest\.cpp|tests/tst_NAMEPage\.qml',
                   STD | QT | OTHER, r'app/(?:domain|ui)/\w+\.hpp', HELPERS['screen']),
    rules=Profile(OWN_FILES,
                  STD | RULES_QT | {'gtest/gtest.h', 'gmock/gmock.h'}, r'app/domain/\w+\.hpp', HELPERS['rules'],
                  RULES_BANNED, 'in a rule. A rule only calculates with what it is given', 400, 60),
    # Questions to the language model and checks of its answers. The connection itself is not theirs.
    model=Profile(OWN_FILES, STD | RULES_QT | {'QJsonArray', 'QJsonDocument', 'QJsonObject', 'QJsonValue', 'gtest/gtest.h', 'gmock/gmock.h'},
                  r'app/(?:domain|model)/\w+\.hpp', HELPERS['model'],
                  RULES_BANNED, 'here. This code only calculates with what it is given', 400, 60),
    # Pages and lists that the app read. They are untrusted, and opening an address is not theirs.
    sources=Profile(OWN_FILES, STD | RULES_QT | {'QJsonArray', 'QJsonDocument', 'QJsonObject', 'QJsonValue', 'QUrlQuery', 'gtest/gtest.h', 'gmock/gmock.h'},
                    r'app/sources/\w+\.hpp', HELPERS['sources'],
                    RULES_BANNED, 'here. This code only calculates with what it is given', 400, 60),
    storage=Profile(OWN_FILES, STD | RULES_QT | {'QByteArrayList', 'QCryptographicHash', 'QJsonArray', 'QJsonDocument', 'QJsonObject', 'QJsonValue',
                                                 'gtest/gtest.h', 'gmock/gmock.h'},
                    r'app/(?:domain|storage)/\w+\.hpp', HELPERS['storage'],
                    STORAGE_BANNED, 'in the data store. The classes Database, RecordCipher and KeyProtector do this', 400, 60, SQL_BANNED),
)
# Backups, updates and restores open whole files as well. DataFiles.hpp does everything else with files.
PROFILES['datafiles'] = PROFILES['storage']._replace(
    helpers=HELPERS['storage'] | HELPERS['datafiles'],
    banned=re.compile(STORAGE_BANNED.pattern.replace('|Database::open', '')))


def allowed_path(path, name, profile='screen'):
    return bool(re.fullmatch(PROFILES[profile].paths.replace('NAME', name), path))


def too_long(path, text, limits):
    """Files and functions over the limits. After clang-format only the first and the last line of a function are not indented."""
    lines, start = text.rstrip('\n').split('\n'), 0
    found = [f'{path}: {len(lines)} lines. A file has at most {limits.lines}. Move a part with its own purpose to a second file'] if len(lines) > limits.lines else []
    for number, line in enumerate(lines):
        if line == '}' and number - start + 1 > limits.function:
            found.append(f'{path}: the function in line {start + 1} has {number - start + 1} lines. At most {limits.function}. Split it into steps with names')
        if line[:1].strip():
            start = number
    return found


def _strip_comments(text):
    pattern = r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/'
    return re.sub(pattern, lambda m: m[0] if m[0].startswith('"') else ' ', text, flags=re.S)


def _open_to_html(code):
    """Counts the Text and Label objects that do not say textFormat: Text.PlainText themselves."""
    code, missing = re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', '""', code), 0
    for start in re.finditer(r'(?<![\w.])(?:Text|Label)\s*\{', code):
        depth, own = 1, []
        for letter in code[start.end():]:
            depth += (letter == '{') - (letter == '}')
            if not depth:
                break
            if depth == 1:
                own.append(letter)
        missing += not re.search(r'\btextFormat\s*:\s*Text\.PlainText\b', ''.join(own))
    return missing


def problems(path, text, own_files, name, profile='screen'):
    """Everything in one file that keeps it from being compiled and run."""
    rules, code = PROFILES[profile], _strip_comments(text)
    found = too_long(path, text, rules) if rules.lines else []
    place = 'to screens' if profile == 'screen' else 'here'
    if path.startswith('tests/') and POINTLESS.search(code):
        found.append(f'{path}: a check that can never fail is not a test')
    if path.endswith('.qml'):
        for module in re.findall(r'^\s*import\s+(\S+)', code, re.M):
            if module not in QML_IMPORTS | {f'App.{name}'}:
                found.append(f'{path}: import {module} is not available to screens')
        found += [f'{path}: {word} is not allowed' for word in sorted(set(QML_BANNED.findall(code)))]
        if path.startswith('tests/') and re.search(r'\bfindChildren\s*\(', code) and not re.search(r'function\s+findChildren\b', code):
            found.append(f'{path}: findChildren does not exist in Qt Quick Test, only findChild. Use the function itemsNamed from the module-tests skill')
        if path.startswith('tests/') and re.search(r'\bof\s+[\w.()"\s,]*\.children\b', code):
            found.append(f'{path}: "for (... of item.children)" fails on GitHub, which has an older Qt. Count with an index: item.children[i]')
        if path.startswith('qml/'):
            if MARKUP.search(code) or (missing := _open_to_html(code)):
                found.append(f'{path}: every Text needs the line textFormat: Text.PlainText' +
                             ('' if MARKUP.search(code) else f'. It is missing {missing} times'))
            if re.search(r'(?<![\w.])ComboBox\s*\{', code):
                found.append(f'{path}: use ChoiceBox from App.Ui instead of ComboBox. It has the same properties')
        return found
    if re.search(r'\\\s*\n|\?\?[=/\'()!<>-]|%:', code):
        found.append(f'{path}: line continuations and trigraphs are not allowed')
    for directive, rest in re.findall(r'^\s*#\s*(\w+)[ \t]*(.*)$', code, re.M):
        if directive == 'pragma' and rest.strip() == 'once':
            continue
        if directive != 'include':
            found.append(f'{path}: #{directive} is not allowed')
            continue
        target = rest.strip()
        header = target[1:-1]
        known = (header in rules.headers or re.fullmatch(rules.own, header)
                 if target.startswith('<') else header in rules.helpers or 'src/' + header in own_files)
        if not known:
            found.append(f'{path}: include {target} is not available {place}')
    code = re.sub(r'#\s*include.*', '', code)
    found += [f'{path}: {word} is not allowed' for word in sorted(set(CPP_BANNED.findall(code)))]
    if JOINED.search(code):
        found.append(f'{path}: joining a QString with u"..." by + fails on GitHub, which has an older Qt. Write u"..."_s, or u\'.\' for one character')
    if rules.words:
        found += [f'{path}: {word} is not allowed in a command' for word in sorted({w.upper() for text in re.findall(r'"((?:\\.|[^"\\\n])*)"', code)
                                                                                    for w in rules.words.findall(text)})]
    if rules.banned:
        code = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', code)
        found += [f'{path}: {word} is not allowed {rules.why}' for word in sorted(set(rules.banned.findall(code)))]
    return found


def strength(files):
    """How many test cases and checks the test files contain."""
    code = '\n'.join(_strip_comments(text) for path, text in files.items() if path.startswith('tests/'))
    return len(CASES.findall(code)), len(CHECKS.findall(code))


def faults(files, count=5):
    """Small deliberate mistakes, spread over the model's source: (path, line number, old line, new line)."""
    found = []
    for path, text in sorted(files.items()):
        if not path.startswith('src/') or not path.endswith('.cpp'):
            continue
        for number, line in enumerate(text.split('\n')):
            if line.strip().startswith(('//', '#', 'static_assert', 'template')) or 'checkIndex' in line:
                continue
            for old, new in SWAPS:
                if old in line:
                    found.append((path, number, line, line.replace(old, new, 1)))
                    break
    if len(found) <= count:
        return found
    return [found[round(i * (len(found) - 1) / (count - 1))] for i in range(count)]
