#pragma once
#include <string>

namespace CrashHandler
{
/// Install global handlers once at the very beginning of main().
void install();

/// Manual logging you can call from your own catch blocks.
void log(const std::string& message);

/// The same for an error that the game survives. It can come back in every frame: only its first three files of a run are
/// written, the rest is counted. The game's own log gets the error too, the 1st, 10th, 100th, ... time.
void logError(const char* file, int line, const std::string& message);

/// Snapshot the active mod list (id + version, comma-separated) into a static
/// buffer so a crash report can record which mods were loaded. Call from a
/// healthy point after mods (re)load - the crash writer only reads the buffer, it
/// never touches the heap. See Options::updateMods().
void setModList(const std::string& mods);

/// Runs the game's main function. On Windows an error on the main thread that nothing inside handles is seen here
/// before the C runtime and SDL end the process for it: when an earlier error of this run already took the first
/// dump, this one gets a log and a dump too. How the process ends does not change.
int guard(int (*game)(int, char**), int argc, char** argv);

/// The same for an error that reaches the last-chance filter on any thread (@a exceptionPointers is a
/// PEXCEPTION_POINTERS). Does nothing when it is the run's only error, or when the ending error is already written.
void endingError(void* exceptionPointers);

/// The dump of the run's first error, which the game survived, and the log and dump of the error that ended it (its
/// dump is empty when it could not be written). All empty in a run with one error, and always off Windows.
std::string firstErrorDump();
std::string endingErrorLog();
std::string endingErrorDump();

/// The line in the log of an ending error; the first error's dump name follows it.
const char* const ENDED_LINE = "This error ended the game. The first error of this run: ";

/// Directory where crash logs/dumps are written (for the test harness to locate
/// a probe log and assert its format). Ensures the directory is resolved.
std::string logDirectory();
}

/// Helper macro: logs message + file + line.
#define CRASH_LOG(msg) \
	CrashHandler::logError(__FILE__, __LINE__, (msg))
