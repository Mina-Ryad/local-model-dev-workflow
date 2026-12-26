#pragma once

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QString>

#include <gtest/gtest.h>

/// Worked examples from JSON files. Each entry has a "rule", an "input" and an "expected" value.
/// The build runs the same test a second time with the folder plan/hidden/services. A failure then names
/// only the rule. APP_SHOW_HIDDEN=1 shows the values, by hand only.
namespace app::testing {

inline bool showsValues() {
    return !qEnvironmentVariableIsSet("APP_EXAMPLE_DIR") || qEnvironmentVariableIsSet("APP_SHOW_HIDDEN");
}

/// The entries of <name>.json. An unreadable or empty file is a failure.
inline QJsonArray exampleCases(const QString& name) {
    const QString folder = qEnvironmentVariable("APP_EXAMPLE_DIR", QStringLiteral(APP_EXAMPLES));
    QFile file(folder + QLatin1Char('/') + name + QStringLiteral(".json"));
    if (!file.open(QIODevice::ReadOnly)) {
        ADD_FAILURE() << "The examples cannot be read: " << name.toStdString();
        return {};
    }
    const QJsonArray cases = QJsonDocument::fromJson(file.readAll()).array();
    EXPECT_FALSE(cases.isEmpty()) << "There are no examples: " << name.toStdString();
    return cases;
}

inline std::string shown(const QJsonValue& value) {
    const QByteArray text = QJsonDocument(QJsonArray{value}).toJson(QJsonDocument::Compact);
    return text.mid(1, text.size() - 2).toStdString();
}

/// Runs every entry. `run` gets the whole entry and returns the result in the form of "expected".
template <typename Run> void matchExamples(const QString& name, Run run) {
    for (const QJsonValue& value : exampleCases(name)) {
        const QJsonObject entry = value.toObject();
        const QJsonValue wanted = entry[QLatin1String("expected")];
        const std::string rule = entry[QLatin1String("rule")].toString().toStdString();
        ASSERT_FALSE(rule.empty() || wanted.isUndefined()) << "An example without a rule or a result";
        const QJsonValue result = run(entry);
        if (result == wanted)
            continue;
        if (showsValues()) {
            ADD_FAILURE() << "Example \"" << rule
                          << "\"\n  Input:    " << shown(entry[QLatin1String("input")])
                          << "\n  Expected: " << shown(wanted) << "\n  Actual:   " << shown(result);
        } else {
            ADD_FAILURE() << "Hidden example, rule not met: " << rule;
        }
    }
}

} // namespace app::testing
