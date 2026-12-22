cmake_minimum_required ( VERSION 3.5 )

project ( ice_check C )

find_package ( Threads REQUIRED )

set ( JUICE_SERVER ON CACHE BOOL "" )
add_subdirectory ( ../../libs/libjuice libjuice )

add_executable ( ice_check ice_check.c )
set_property ( TARGET ice_check PROPERTY C_STANDARD 11 )
target_link_libraries ( ice_check juice )
if ( MSVC )
  target_compile_definitions ( ice_check PRIVATE _CRT_SECURE_NO_WARNINGS )
endif ()
