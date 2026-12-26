#pragma once

#include <QString>

namespace app {

/// The text in one line with at most `most` characters. A text that is too long ends with "…", if possible
/// after a whole word.
QString shortText(const QString& text, qsizetype most);

} // namespace app
