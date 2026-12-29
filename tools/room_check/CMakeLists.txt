cmake_minimum_required ( VERSION 3.5 )

project ( room_check C CXX )

set ( CMAKE_CXX_STANDARD 17 )
set ( CMAKE_CXX_STANDARD_REQUIRED ON )
find_package ( Threads REQUIRED )

set ( ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../.. )
add_subdirectory ( ${ROOT}/libs/libjuice libjuice )

set ( COOP ${ROOT}/src/CoopMod )
add_executable ( room_check room_check.cpp ${COOP}/CoopHttp.cpp ${COOP}/connectionUDP/direct_link.cpp
  ${COOP}/connectionUDP/relay_link.cpp ${COOP}/connectionUDP/room_service_client.cpp )
target_link_libraries ( room_check juice Threads::Threads ${CMAKE_DL_LIBS} )

if ( MSVC )
  # x64 only, with the libraries that the game's own project uses.
  target_sources ( room_check PRIVATE ${ROOT}/deps/src/jsoncpp/json_reader.cpp ${ROOT}/deps/src/jsoncpp/json_value.cpp
    ${ROOT}/deps/src/jsoncpp/json_writer.cpp )
  target_include_directories ( room_check PRIVATE ${ROOT}/deps/include ${ROOT}/deps/include/SDL ${ROOT}/deps/include/SDL_net
    ${ROOT}/deps/include/libsodium )
  target_link_directories ( room_check PRIVATE ${ROOT}/deps/lib/x64 )
  target_link_libraries ( room_check SDL SDL_net libsodium ws2_32 )
  add_custom_command ( TARGET room_check POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ROOT}/deps/lib/x64/SDL.dll
    ${ROOT}/deps/lib/x64/SDL_net.dll ${ROOT}/deps/lib/x64/libsodium.dll $<TARGET_FILE_DIR:room_check> )
else ()
  find_package ( PkgConfig REQUIRED )
  pkg_check_modules ( DEPS REQUIRED IMPORTED_TARGET sdl SDL_net libsodium jsoncpp )
  target_link_libraries ( room_check PkgConfig::DEPS )
  if ( WIN32 )
    # The Windows XP build. SDL asks for a program without a console.
    target_link_libraries ( room_check winhttp ws2_32 iphlpapi -static -Wl,--subsystem,console )
  endif ()
endif ()
