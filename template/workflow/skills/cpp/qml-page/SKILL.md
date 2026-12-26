---
name: qml-page
description: Use when writing or changing a __APP_NAME__ QML page.
---

# Pages

- The root is `ScrollView` or `Item` with `required property Workspace workspace` and `required property Navigation navigation`.
- Import `QtQuick`, `QtQuick.Controls`, `QtQuick.Layouts`, `App.Ui` and the screen's own module. No versions. Use `QtQuick.Templates as T` for custom controls.
- Start with `PageHeader`. Use `AppButton` with `primary: true` for at most one action.
- Every color, font size and gap comes from `Theme`. Never write a color code.
- Show `Notice` when a list is empty. Its title says what is missing and its message what to do.
- Delegates declare each role as `required property` with its type. Use `date` for times, never `var`.
- A delegate for a plain list of texts declares `required property string modelData`.
- Every row of every list needs `Accessible.role: Accessible.ListItem` and an `Accessible.name`, also in a second or small list.
- Rows are either separate cards with a border and a gap, or lines in one panel with a divider. Never both.
- Show dates with `toLocaleDateString(Qt.locale(), Locale.ShortFormat)`.
- Status is always words plus `StatusLabel`, never color alone.
- Give each control a test uses an `objectName`. Custom controls need `Accessible.role` and `Accessible.name`.
- Everything works from the keyboard. Show focus with `visualFocus`.
- The page must work from 620 to 1600 pixels wide. Two columns become one with `GridLayout` and `columns: width < 760 ? 1 : 2`.
- Inside a layout use `Layout.*`, not `width` or `anchors`.
- Every `Text` has the line `textFormat: Text.PlainText`. Without it, text from a web page could load pictures from the network.
- Show text from the data only in `Text`, `StatusLabel`, `Notice`, `PageHeader` or `ChoiceBox`, never in the `text` of a `CheckBox`, `Switch`, `GroupBox` or tooltip.
- Use `ChoiceBox` from `App.Ui` instead of `ComboBox`. It has the same properties.
- `ChoiceBox`, `TextField`, `CheckBox` and `Switch` already follow the theme. Do not restyle them. Give each an `Accessible.name` when no label belongs to it.
- Wrap text with `qsTr()` and use `%1`. Long text wraps or elides.
- No rules or calculations in QML. Ask the model.
- Unavailable: `XMLHttpRequest`, `Qt.openUrlExternally`, `Qt.createQmlObject`, file dialogs and network images. The build refuses them.
