#include "ExampleData.hpp"

#include <app/domain/Percent.hpp>

#include <gtest/gtest.h>

namespace app {
namespace {

QJsonValue result(const QJsonObject& entry) {
    const QJsonObject input = entry[QLatin1String("input")].toObject();
    const auto percent =
        percentOf(input[QLatin1String("part")].toInteger(), input[QLatin1String("whole")].toInteger());
    return percent ? QJsonValue(*percent) : QJsonValue(QJsonValue::Null);
}

TEST(Percent, MatchesTheExamples) {
    testing::matchExamples(QStringLiteral("percent"), result);
}

TEST(Percent, StaysRightForVeryLargeNumbers) {
    constexpr qint64 most = std::numeric_limits<qint64>::max();
    EXPECT_EQ(percentOf(most / 2, most), 50);
    EXPECT_EQ(percentOf(most - 1, most), 99);
    EXPECT_EQ(percentOf(most, most), 100);
}

} // namespace
} // namespace app
