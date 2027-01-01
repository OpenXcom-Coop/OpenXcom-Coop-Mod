# Static library for the CMake builds. src/OpenXcom.2010.vcxproj lists the same files.

# The project that adds this folder calls find_package ( Threads ) first.


add_library ( juice STATIC
  src/addr.c
  src/agent.c
  src/base64.c
  src/conn.c
  src/conn_mux.c
  src/conn_poll.c
  src/conn_thread.c
  src/const_time.c
  src/crc32.c
  src/hash.c
  src/hmac.c
  src/ice.c
  src/juice.c
  src/log.c
  src/random.c
  src/server.c
  src/stun.c
  src/tcp.c
  src/timestamp.c
  src/turn.c
  src/udp.c
  src/win_compat.c
)
set_property ( TARGET juice PROPERTY C_STANDARD 11 )
target_include_directories ( juice PUBLIC include PRIVATE include/juice src )
target_compile_definitions ( juice PUBLIC JUICE_STATIC PRIVATE USE_NETTLE=0 RELEASE=1 )
# An agent whose checks get no answer for 30 seconds would stop sending for good. On a full line the checks are lost by
# chance, and the game decides itself when the other player is gone.
target_compile_definitions ( juice PRIVATE JUICE_DISABLE_CONSENT_FRESHNESS=1 )
target_link_libraries ( juice PUBLIC Threads::Threads )
target_compile_definitions ( juice PRIVATE NO_SERVER )
if ( WIN32 )
  target_compile_definitions ( juice PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX _CRT_SECURE_NO_WARNINGS )
  target_link_libraries ( juice PUBLIC ws2_32 advapi32 )
endif ()
