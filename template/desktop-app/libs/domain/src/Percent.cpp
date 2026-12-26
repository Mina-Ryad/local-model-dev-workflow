#include <app/domain/Percent.hpp>

#include <algorithm>
#include <limits>

namespace app {

namespace {

constexpr int full = 100;
/// Above this, multiplying by 200 would no longer fit into the number.
constexpr qint64 mostWhole = std::numeric_limits<qint64>::max() / (4LL * full);

} // namespace

std::optional<int> percentOf(qint64 part, qint64 whole) {
    if (whole <= 0 || part < 0 || part > whole)
        return std::nullopt;
    if (part == whole)
        return full;
    // Very large numbers lose their last digits, which cannot change a whole percent by more than the
    // rounding.
    while (whole > mostWhole) {
        part /= 2;
        whole /= 2;
    }
    const auto rounded = static_cast<int>(((part * 2 * full) + whole) / (whole * 2));
    return std::min(rounded, full - 1);
}

} // namespace app
