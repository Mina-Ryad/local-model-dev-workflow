#pragma once

#include <QtGlobal>

#include <optional>

namespace app {

/// How much of `whole` is `part`, in whole percent from 0 to 100. A half is rounded up, but only a finished
/// whole gives 100. Nothing when `whole` is not positive, or `part` lies outside 0 to `whole`.
std::optional<int> percentOf(qint64 part, qint64 whole);

} // namespace app
