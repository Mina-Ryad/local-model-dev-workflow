---
name: module-tests
description: Use when writing or repairing tests for a __APP_NAME__ module.
---

# Tests

## Model tests, GoogleTest

- Include `FakeSource.hpp` and `WithEventLoop.hpp`. Push a snapshot into `FakeSource`, call `refresh()`, and wait with `QSignalSpy::wait()` or `QTest::qWaitFor`.
- Build snapshots in the test from `emptySnapshot()` so each expected value is visible beside its cause.
- Cover the empty snapshot, one normal case, each filter, the boundary of each limit, and new data replacing old data.
- Test your own list model once with `QAbstractItemModelTester` in `Fatal` mode.
- Each test must fail when the code is wrong. Afterwards `==`, `<` and `&&` in your model are changed on purpose, and your tests should notice.
- Assert exact values. `EXPECT_FALSE(x.isEmpty())` alone proves little.

## Page tests, Qt Quick Test

- `workspace`, `navigation` and `preferences` already exist as context properties with the sample data. Copy the setup of `tst_HomePage.qml`.
- Set the `TestCase` size and `when: windowShown`. Create the page with `createTemporaryObject` in `init()`.
- Find items with `findChild(page, "objectName")`. Act with `mouseClick` or `keyClick`, then check the visible result.
- `findChild` returns only the first item. `findChildren` does not exist. To count rows, or to take the second one, add this function to the test and write `itemsNamed(page, "leadRow")`:

```qml
    function itemsNamed(root, name) {
        const found = []
        for (let i = 0; i < root.children.length; ++i) {
            const child = root.children[i]
            if (child.objectName === name)
                found.push(child)
            found.push(...itemsNamed(child, name))
        }
        return found
    }
```

- A `ListView` or `Repeater` in a layout builds its rows only on the first frames. Right after `createTemporaryObject` there is often just one row. Write `tryVerify(() => itemsNamed(page, "leadRow").length === 4)` before you use the rows, and again after a filter or a choice changed them. When a test finds one row instead of all, this is the reason. Do not change the size of the page for it.
- Test at least one action from the keyboard.

Never skip a test, sleep for a fixed time, or repeat the implementation inside the expectation.
