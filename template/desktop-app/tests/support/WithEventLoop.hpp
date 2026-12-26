#pragma once

#include <QCoreApplication>

#include <gtest/gtest.h>

/// Base for tests that wait for signals. Creates the application object once.
class WithEventLoop : public testing::Test {
protected:
    static void SetUpTestSuite() {
        static int count = 1;
        static char name[] = "test";
        static char* arguments[] = {name, nullptr};
        if (!QCoreApplication::instance())
            new QCoreApplication(count, arguments);
    }
};
