# Build helpers shared by every module. Use them instead of repeating options per target.
# Tests set QT_FORCE_STDERR_LOGGING, because Qt on Windows hides test results from a program without a console.

# Compiler options for first-party code.
function(app_configure target)
    # Code that Qt generates from QML does not pass the two stricter checks.
    set(plain_cpp "$<NOT:$<BOOL:$<TARGET_PROPERTY:QT_QML_MODULE_URI>>>")
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic
        "$<${plain_cpp}:-Wshadow>" "$<${plain_cpp}:-Wconversion>")
    if(APP_WERROR)
        target_compile_options(${target} PRIVATE -Werror)
    endif()
    if(APP_COVERAGE)
        target_compile_options(${target} PRIVATE --coverage -O0)
        target_link_options(${target} PUBLIC --coverage)
    endif()
    if(APP_SANITIZE)
        target_compile_options(${target} PUBLIC -fsanitize=${APP_SANITIZE} -fno-omit-frame-pointer)
        target_link_options(${target} PUBLIC -fsanitize=${APP_SANITIZE})
    endif()
endfunction()

# Product code spells out text encodings. Tests may use plain string literals.
function(app_require_explicit_text target)
    target_compile_definitions(${target} PRIVATE QT_NO_CAST_FROM_ASCII QT_NO_CAST_TO_ASCII QT_NO_FOREACH)
endfunction()

# app_add_library(domain SOURCES ... LINKS ...)
# Creates app_domain and App::domain. Public headers go in include/app/domain.
function(app_add_library name)
    cmake_parse_arguments(PARSE_ARGV 1 arg "" "" "SOURCES;LINKS")
    set(target app_${name})
    qt_add_library(${target} STATIC ${arg_SOURCES})
    add_library(App::${name} ALIAS ${target})
    target_include_directories(${target} PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/include")
    target_link_libraries(${target} PUBLIC ${arg_LINKS})
    app_configure(${target})
    app_require_explicit_text(${target})
endfunction()

# app_add_test(domain SOURCES ... LINKS ... EXAMPLES): one GoogleTest program per module.
# EXAMPLES: tests named MatchesTheExamples read tests/data, and run once more with plan/hidden/services.
function(app_add_test name)
    if(NOT APP_TESTS)
        return()
    endif()
    cmake_parse_arguments(PARSE_ARGV 1 arg "EXAMPLES" "" "SOURCES;LINKS")
    set(target app_${name}_test)
    qt_add_executable(${target} ${arg_SOURCES} "${PROJECT_SOURCE_DIR}/tests/support/TestMain.cpp")
    target_link_libraries(${target} PRIVATE ${arg_LINKS} GTest::gmock Qt6::Test)
    target_include_directories(${target} PRIVATE "${PROJECT_SOURCE_DIR}/tests/support")
    app_configure(${target})
    add_test(NAME ${name} COMMAND ${target})
    set_tests_properties(${name} PROPERTIES
        TIMEOUT 60
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;QT_FORCE_STDERR_LOGGING=1"
    )
    if(arg_EXAMPLES)
        target_compile_definitions(${target} PRIVATE APP_EXAMPLES="${CMAKE_CURRENT_SOURCE_DIR}/tests/data")
        add_test(NAME ${name}_hidden COMMAND ${target} --gtest_filter=*.MatchesTheExamples)
        set_tests_properties(${name}_hidden PROPERTIES
            TIMEOUT 60
            ENVIRONMENT "QT_FORCE_STDERR_LOGGING=1;APP_EXAMPLE_DIR=${PROJECT_SOURCE_DIR}/plan/hidden/services"
        )
    endif()
endfunction()

# app_add_screen(Home MODEL_SOURCES ... QML ... TESTS ... QML_TESTS ...)
# Builds the QML module App.Home from one folder. The page must be <Name>Page.qml.
# The app finds the page by name, so a new screen needs no change outside screens/.
function(app_add_screen name)
    cmake_parse_arguments(PARSE_ARGV 1 arg "" "" "MODEL_SOURCES;QML;TESTS;QML_TESTS")
    string(TOLOWER ${name} lower)
    set(target app_screen_${lower})

    foreach(file IN LISTS arg_QML)
        get_filename_component(alias ${file} NAME)
        set_source_files_properties(${file} PROPERTIES QT_RESOURCE_ALIAS ${alias})
    endforeach()
    qt_add_library(${target} STATIC)
    qt_add_qml_module(${target}
        URI App.${name}
        VERSION 1.0
        RESOURCE_PREFIX /qt/qml
        OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/qml/App/${name}"
        # qmllint finds the types of the shared module through these two lines.
        IMPORT_PATH "${CMAKE_BINARY_DIR}/qml"
        DEPENDENCIES App.Ui
        SOURCES ${arg_MODEL_SOURCES}
        QML_FILES ${arg_QML}
    )
    target_include_directories(${target} PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/src")
    target_link_libraries(${target} PUBLIC App::ui)
    app_configure(${target})
    app_require_explicit_text(${target})
    set_property(GLOBAL APPEND PROPERTY APP_SCREEN_TARGETS ${target})

    if(arg_TESTS)
        app_add_test(${lower}_model SOURCES ${arg_TESTS} LINKS ${target})
    endif()
    if(arg_QML_TESTS AND APP_TESTS)
        set(test_target ${target}_qml_test)
        qt_add_executable(${test_target} "${PROJECT_SOURCE_DIR}/tests/support/QmlTestMain.cpp")
        target_link_libraries(${test_target} PRIVATE ${target} ${target}plugin app_uiplugin Qt6::QuickTest)
        app_configure(${test_target})
        add_test(NAME ${lower}_page
            COMMAND ${test_target} -input "${CMAKE_CURRENT_SOURCE_DIR}/tests")
        set_tests_properties(${lower}_page PROPERTIES
            TIMEOUT 60
            ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;QT_FORCE_STDERR_LOGGING=1"
        )
    endif()
endfunction()

# Links the window and every built screen into a program.
function(app_link_app target)
    get_property(screens GLOBAL PROPERTY APP_SCREEN_TARGETS)
    target_link_libraries(${target} PRIVATE App::shell app_shellplugin app_uiplugin)
    foreach(screen IN LISTS screens)
        target_link_libraries(${target} PRIVATE ${screen} ${screen}plugin)
    endforeach()
endfunction()
