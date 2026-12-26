cmake_minimum_required(VERSION 3.25)
project(__APP_NAME__ VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(APP_TESTS "Build the test suites" ON)
option(APP_WERROR "Treat compiler warnings as errors" OFF)
option(APP_COVERAGE "Collect coverage counters (GCC)" OFF)
set(APP_SANITIZE "" CACHE STRING "Sanitizers to enable, for example address,undefined")

find_package(Qt6 6.4 REQUIRED COMPONENTS Concurrent Core Gui Qml Quick QuickControls2)
qt_standard_project_setup()
if(COMMAND qt_policy)
    # QML modules live under /qt/qml, and nested folders need no extra qmldir file.
    qt_policy(SET QTP0001 NEW)
    if(QT_KNOWN_POLICY_QTP0004)
        qt_policy(SET QTP0004 NEW)
    endif()
endif()

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")
include(AppTargets)

if(APP_TESTS)
    enable_testing()
    find_package(Qt6 6.4 REQUIRED COMPONENTS QuickTest Test)
    find_package(GTest REQUIRED)
endif()

add_subdirectory(libs)
add_subdirectory(screens)
# The window and the tests of the whole app come with the first screens.
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/apps/main/CMakeLists.txt")
    add_subdirectory(apps/main)
endif()
if(APP_TESTS AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/tests/CMakeLists.txt")
    add_subdirectory(tests)
endif()
