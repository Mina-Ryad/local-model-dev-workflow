# Records and rules. Qt Core only.
app_add_library(domain
    SOURCES
        include/app/domain/Percent.hpp
        src/Percent.cpp
    LINKS Qt6::Core
)
app_add_test(domain
    SOURCES
        tests/PercentTest.cpp
    LINKS App::domain
    EXAMPLES
)
