#include "ExampleData.hpp"

#include <app/domain/ShortText.hpp>

#include <gtest/gtest.h>

namespace app {
namespace {

QJsonValue result(const QJsonObject& entry) {
    const QJsonObject input = entry[QLatin1String("input")].toObject();
    return shortText(input[QLatin1String("text")].toString(), input[QLatin1String("most")].toInteger());
}

TEST(ShortText, MatchesTheExamples) {
    testing::matchExamples(QStringLiteral("shorttext"), result);
}

TEST(ShortText, NeverGetsLongerThanAllowed) {
    const QString text = QStringLiteral("One two  three, four-five sixseveneight nine");
    for (qsizetype most = 0; most <= text.size(); ++most)
        EXPECT_LE(shortText(text, most).size(), most) << most;
}

} // namespace
} // namespace app
