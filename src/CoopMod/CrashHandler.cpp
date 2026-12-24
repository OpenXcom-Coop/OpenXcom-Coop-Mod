#include "CrashHandler.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <cwchar>
#include <exception>
#include <sstream>
#include <string>

#include "../Engine/Logger.h"
#include "../version.h"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dbghelp.h>
#include <signal.h>

#pragma comment(lib, "Dbghelp.lib")

#else
// ---- POSIX (Linux, macOS, etc.) ----
#include <execinfo.h>
#include <limits.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#endif

namespace
{
char g_logDir[1024] = {0}; // UTF-8, as every path in this file
std::atomic<unsigned> g_fileSeq{0};

// Active mod list, snapshotted from a HEALTHY thread (Options::updateMods) into a
// plain fixed buffer. The crash writer only fputs this buffer, so it never walks
// the (possibly corrupt) heap at crash time. See CrashHandler::setModList.
char g_modList[8192] = "(not captured)";

// An error that the game survives can come back in every frame. Its first files say what there is to say, so a run writes
// no more than these for the same error and counts the rest. The error that ends the run is not counted here: it always
// gets its files. A fixed table, because the vectored handler counts too and must not use the heap.
const unsigned SAME_ERROR_FILES = 3;
struct CountedError
{
	std::atomic<unsigned long long> key; // 0: a free entry
	std::atomic<unsigned> times;
};
CountedError g_countedErrors[64];

// How often the run has seen this error, this time included. When the table is full, a new error counts as one that
// already has its files.
unsigned countError(unsigned long long key)
{
	if (key == 0)
		key = 1;
	for (CountedError& error : g_countedErrors)
	{
		unsigned long long used = 0;
		if (error.key.compare_exchange_strong(used, key) || used == key)
			return ++error.times;
	}
	return SAME_ERROR_FILES + 1;
}

#ifdef _WIN32
// Windows gets every path in UTF-16: its system code page does not have every letter a folder can be named with, and the
// rest of the game takes a path as UTF-8. The buffers are the caller's, so the crash writer converts without the heap.
const int WIDE_PATH = 1400;
void toWidePath(const char* path, wchar_t (&out)[WIDE_PATH])
{
	if (MultiByteToWideChar(CP_UTF8, 0, path, -1, out, WIDE_PATH) == 0)
		out[0] = L'\0';
}

// The file of a module of this process, "" when it is not known.
const size_t MODULE_PATH = MAX_PATH * 3;
void modulePath(HMODULE mod, char (&out)[MODULE_PATH])
{
	wchar_t wide[MAX_PATH] = {0};
	GetModuleFileNameW(mod, wide, MAX_PATH);
	wide[MAX_PATH - 1] = L'\0';
	if (WideCharToMultiByte(CP_UTF8, 0, wide, -1, out, (int)sizeof(out), nullptr, nullptr) == 0)
		out[0] = '\0';
}

// Makes `dir` the crash-log folder. False when its name is too long.
bool setLogDir(const wchar_t* dir)
{
	if (WideCharToMultiByte(CP_UTF8, 0, dir, -1, g_logDir, (int)sizeof(g_logDir), nullptr, nullptr) == 0)
	{
		g_logDir[0] = '\0';
		return false;
	}
	CreateDirectoryW(dir, nullptr); // OK if exists
	return true;
}
#endif

// Opens a crash log to write at its end.
FILE* openForAppend(const char* path)
{
#ifdef _WIN32
	wchar_t wide[WIDE_PATH];
	toWidePath(path, wide);
	return _wfopen(wide, L"a");
#else
	return std::fopen(path, "a");
#endif
}

// OXC_CRASHLOG_DIR, when set and not empty, names the crash-log folder. The co-op
// test harness sets one folder per test lane, so a crash in one lane is never counted by another
// lane's test. Unset (every player) or too long: false, and initLogDir keeps <exe dir>/crashlogs.
bool useForcedLogDir()
{
#ifdef _WIN32
	wchar_t forced[sizeof(g_logDir)];
	const DWORD len = GetEnvironmentVariableW(L"OXC_CRASHLOG_DIR", forced, (DWORD)sizeof(g_logDir));
	return len != 0 && len < sizeof(g_logDir) && setLogDir(forced);
#else
	const char* forced = std::getenv("OXC_CRASHLOG_DIR");
	if (!forced || forced[0] == '\0' || std::strlen(forced) >= sizeof(g_logDir))
		return false;
	std::snprintf(g_logDir, sizeof(g_logDir), "%s", forced);
	mkdir(g_logDir, 0755);
	return true;
#endif
}

#ifdef _WIN32
void initLogDir()
{
	if (g_logDir[0] != '\0')
		return;
	if (useForcedLogDir()) // the harness's per-lane crash folder
		return;

	wchar_t exePath[MAX_PATH + 16] = {0}; // room for the folder's name
	DWORD len = GetModuleFileNameW(nullptr, exePath, MAX_PATH);
	if (len == 0 || len == MAX_PATH)
	{
		std::strcpy(g_logDir, "."); // fallback
		return;
	}

	wchar_t* lastSlash = std::wcsrchr(exePath, L'\\');
	if (!lastSlash)
		lastSlash = std::wcsrchr(exePath, L'/');
	if (lastSlash)
		*lastSlash = L'\0';

	std::wcscat(exePath, L"\\crashlogs");
	if (!setLogDir(exePath))
		std::strcpy(g_logDir, ".");
}
#else
void initLogDir()
{
	if (g_logDir[0] != '\0')
		return;
	if (useForcedLogDir()) // the harness's per-lane crash folder
		return;

	char cwd[PATH_MAX] = {0};
	if (!getcwd(cwd, sizeof(cwd)))
	{
		std::strcpy(g_logDir, ".");
	}
	else
	{
		std::snprintf(g_logDir, sizeof(g_logDir), "%s/crashlogs", cwd);
	}
	mkdir(g_logDir, 0755);
}
#endif

static void localtime_safe(std::time_t t, std::tm& outTm)
{
#ifdef _WIN32
	localtime_s(&outTm, &t);
#else
	localtime_r(&t, &outTm);
#endif
}

// Build a "crash_<timestamp>_<seq>.<ext>" path inside the crash-log dir. The
// same stamp is reused for a crash's .log and .dmp so they pair up on disk.
void makeCrashPath(char* out, size_t n, unsigned seq, const char* ext)
{
	initLogDir();

	const auto now = std::chrono::system_clock::now();
	const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()) % 1000;
	const std::time_t tt = std::chrono::system_clock::to_time_t(now);
	std::tm lt{};
	localtime_safe(tt, lt);

	const char sep =
#ifdef _WIN32
		'\\';
#else
		'/';
#endif

	std::snprintf(
		out, n,
		"%s%ccrash_%04d%02d%02d_%02d%02d%02d_%03lld_%u.%s",
		g_logDir, sep,
		lt.tm_year + 1900, lt.tm_mon + 1, lt.tm_mday,
		lt.tm_hour, lt.tm_min, lt.tm_sec,
		(long long)ms.count(),
		seq, ext);
}

#ifdef _WIN32
// Emit a build-identity block so an address in this log can be tied back to the
// exact binary (and thus its PDB). ASLR is off (RandomizedBaseAddress=false),
// so ExceptionAddress = ImageBase + RVA; logging the base + the PE link
// timestamp lets a dev pick the matching build and compute the RVA offline.
void writeBuildIdentity(FILE* f)
{
	std::fprintf(f, "Version: %s%s\n", OPENXCOM_VERSION_SHORT, OPENXCOM_VERSION_GIT);
	std::fprintf(f, "Compiled: %s %s\n", __DATE__, __TIME__);

	HMODULE mod = GetModuleHandleA(nullptr);
	if (!mod)
		return;

	char modPath[MODULE_PATH];
	modulePath(mod, modPath);

	// PE header -> link TimeDateStamp + SizeOfImage (fingerprint the binary).
	DWORD timeStamp = 0, imageSize = 0;
	auto* dos = (IMAGE_DOS_HEADER*)mod;
	if (dos->e_magic == IMAGE_DOS_SIGNATURE)
	{
		auto* nt = (IMAGE_NT_HEADERS*)((BYTE*)mod + dos->e_lfanew);
		if (nt->Signature == IMAGE_NT_SIGNATURE)
		{
			timeStamp = nt->FileHeader.TimeDateStamp;
			imageSize = nt->OptionalHeader.SizeOfImage;
		}
	}

	std::fprintf(f, "Module: %s\n", modPath);
	std::fprintf(f, "ImageBase: 0x%llX  SizeOfImage: 0x%lX  PE-TimeDateStamp: 0x%08lX\n",
		(unsigned long long)(DWORD64)mod, (unsigned long)imageSize, (unsigned long)timeStamp);
}

bool g_symbolsInitialized = false;

void initSymbols()
{
	if (g_symbolsInitialized)
		return;

	HANDLE process = GetCurrentProcess();
	SymSetOptions(SYMOPT_UNDNAME | SYMOPT_DEFERRED_LOADS | SYMOPT_LOAD_LINES);

	if (SymInitialize(process, nullptr, TRUE))
		g_symbolsInitialized = true;
}

// Format an address as "module+0xRVA symbolName (file:line) [0xABSOLUTE]".
// The module+RVA form is ASLR-independent and resolvable offline against the
// matching PDB/map; the symbol/line parts only appear when a PDB is present.
std::string formatAddress(void* addr)
{
	std::ostringstream oss;
	DWORD64 address = (DWORD64)addr;

	// module + RVA (works with no PDB at all)
	HMODULE mod = nullptr;
	if (GetModuleHandleExA(
			GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
			(LPCSTR)addr, &mod) && mod)
	{
		char modPath[MODULE_PATH];
		modulePath(mod, modPath);
		const char* base = std::strrchr(modPath, '\\');
		base = base ? base + 1 : modPath;
		oss << base << "+0x" << std::hex << (address - (DWORD64)mod);
	}
	else
	{
		oss << "0x" << std::hex << address;
	}

	initSymbols();
	if (g_symbolsInitialized)
	{
		HANDLE process = GetCurrentProcess();

		char buffer[sizeof(SYMBOL_INFO) + 256] = {};
		PSYMBOL_INFO sym = (PSYMBOL_INFO)buffer;
		sym->SizeOfStruct = sizeof(SYMBOL_INFO);
		sym->MaxNameLen = 255;
		DWORD64 symDisp = 0;
		if (SymFromAddr(process, address, &symDisp, sym))
			oss << " " << sym->Name << "+0x" << std::hex << symDisp;

		IMAGEHLP_LINE64 line;
		DWORD disp = 0;
		std::memset(&line, 0, sizeof(line));
		line.SizeOfStruct = sizeof(line);
		if (SymGetLineFromAddr64(process, address, &disp, &line))
			oss << " (" << line.FileName << ":" << std::dec << line.LineNumber << ")";
	}

	oss << " [0x" << std::hex << address << "]";
	return oss.str();
}

// Walk the faulting thread using its captured CONTEXT (StackWalk64), rather than
// RtlCaptureStackBackTrace on the handler's own stack. This yields the real
// crash frames, including those below the exception dispatcher.
void writeStackWalk(FILE* f, const CONTEXT* ctxIn)
{
	if (!ctxIn)
		return;

	initSymbols();

	CONTEXT ctx = *ctxIn; // StackWalk64 mutates the context
	HANDLE process = GetCurrentProcess();
	HANDLE thread = GetCurrentThread();

	STACKFRAME64 frame;
	std::memset(&frame, 0, sizeof(frame));
	DWORD machine;
#if defined(_M_X64)
	machine = IMAGE_FILE_MACHINE_AMD64;
	frame.AddrPC.Offset = ctx.Rip;
	frame.AddrFrame.Offset = ctx.Rbp;
	frame.AddrStack.Offset = ctx.Rsp;
#elif defined(_M_IX86)
	machine = IMAGE_FILE_MACHINE_I386;
	frame.AddrPC.Offset = ctx.Eip;
	frame.AddrFrame.Offset = ctx.Ebp;
	frame.AddrStack.Offset = ctx.Esp;
#else
	machine = IMAGE_FILE_MACHINE_UNKNOWN;
#endif
	frame.AddrPC.Mode = AddrModeFlat;
	frame.AddrFrame.Mode = AddrModeFlat;
	frame.AddrStack.Mode = AddrModeFlat;

	std::fprintf(f, "Stack (faulting thread):\n");
	for (int i = 0; i < 64; ++i)
	{
		if (!StackWalk64(machine, process, thread, &frame, &ctx,
				nullptr, SymFunctionTableAccess64, SymGetModuleBase64, nullptr))
			break;
		if (frame.AddrPC.Offset == 0)
			break;
		std::fprintf(f, "  #%d %s\n", i, formatAddress((void*)frame.AddrPC.Offset).c_str());
	}
}

// The thread inside writeMiniDump, 0 when none is. MiniDumpWriteDump is not
// thread safe, and a thread that fails inside it must not start another dump.
std::atomic<DWORD> g_dumpThread{0};

// Waits for another thread's dump to end. False when this thread is itself
// inside the writer, or when the other one does not finish.
bool enterDumpWriter()
{
	const DWORD me = GetCurrentThreadId();
	for (int i = 0; i < 1000; ++i)
	{
		DWORD writer = 0;
		if (g_dumpThread.compare_exchange_strong(writer, me))
			return true;
		if (writer == me)
			return false;
		Sleep(10);
	}
	return false;
}

// Write a minidump next to the .log so it can be opened in VS/WinDbg with the
// matching PDB for a fully symbolized stack + locals. `dumpPath` (CRASH_PATH
// chars) receives its path. False when no dump was written.
const size_t CRASH_PATH = 1400;
bool writeMiniDump(unsigned seq, PEXCEPTION_POINTERS info, char* dumpPath)
{
	if (!enterDumpWriter())
		return false;
	makeCrashPath(dumpPath, CRASH_PATH, seq, "dmp");

	wchar_t widePath[WIDE_PATH];
	toWidePath(dumpPath, widePath);
	HANDLE file = CreateFileW(widePath, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
		FILE_ATTRIBUTE_NORMAL, nullptr);
	if (file == INVALID_HANDLE_VALUE)
	{
		g_dumpThread = 0;
		return false;
	}

	MINIDUMP_EXCEPTION_INFORMATION mei;
	mei.ThreadId = GetCurrentThreadId();
	mei.ExceptionPointers = info;
	mei.ClientPointers = FALSE;

	// Normal (stacks + thread contexts + module list) is enough to symbolize the
	// crash; IndirectlyReferencedMemory pulls in what stack pointers point at
	// (locals' objects) for a few MB more, rather than the tens of MB that
	// WithDataSegs would add by dumping every global.
	const MINIDUMP_TYPE type = (MINIDUMP_TYPE)(
		MiniDumpNormal | MiniDumpWithThreadInfo |
		MiniDumpWithIndirectlyReferencedMemory | MiniDumpWithUnloadedModules);

	const BOOL written = MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), file, type,
		info ? &mei : nullptr, nullptr, nullptr);

	CloseHandle(file);
	g_dumpThread = 0;
	return written != FALSE;
}

// A fatal SEH may unwind through a noexcept frame into std::terminate instead of
// reaching SetUnhandledExceptionFilter, so more than one handler can race to dump.
// Write exactly one minidump of a run's FIRST error - from whichever handler
// first sees it (the VEH, which still holds the real faulting CONTEXT).
//
// The VEH also sees an error that something handles (the C++ runtime turns a
// memory error in a type check into an ordinary C++ error), so the game can run
// on after that dump. The error that ends the game later then gets a second dump
// (writeEnding), from the handler that knows it is the end. Never more than two.
std::atomic<DWORD> g_terminating{0};     // the thread that std::terminate or abort() is ending the game on
std::atomic<bool> g_dumpWritten{false};  // the first error's dump is taken
std::atomic<bool> g_endWritten{false};   // the ending error's log and dump are taken: no more dumps
std::atomic<bool> g_endDone{false};      // ... and they are on disk
std::atomic<unsigned> g_firstErrorId{0}; // SeenError::id of the first dump's error, 0 when the VEH did not see it
char g_firstDumpPath[CRASH_PATH] = {0};
char g_endLogPath[CRASH_PATH] = {0};
char g_endDumpPath[CRASH_PATH] = {0};

// The last error this thread's vectored handler wrote a log for.
struct SeenError
{
	unsigned id; // 1, 2, ... over all threads; 0: none yet
	unsigned seq;
	EXCEPTION_RECORD* record; // on the thread's stack while the error is being handled
	CONTEXT* context;
	EXCEPTION_RECORD copy;
	char logPath[CRASH_PATH];
};
thread_local SeenError t_seen;
std::atomic<unsigned> g_seenCount{0};

void tryWriteMiniDumpOnce(unsigned seq, PEXCEPTION_POINTERS info, unsigned errorId)
{
	bool expected = false;
	if (!g_dumpWritten.compare_exchange_strong(expected, true))
		return;
	g_firstErrorId = errorId;
	writeMiniDump(seq, info, g_firstDumpPath);
}

bool sameError(const EXCEPTION_RECORD& a, const EXCEPTION_RECORD& b)
{
	return a.ExceptionCode == b.ExceptionCode && a.ExceptionAddress == b.ExceptionAddress
		&& a.NumberParameters == b.NumberParameters
		&& std::memcmp(a.ExceptionInformation, b.ExceptionInformation, sizeof(a.ExceptionInformation)) == 0;
}

// Marks the log at logPath as the ending error's, then writes its dump. The log
// comes first: a dying process may not get as far as the dump.
void writeEnding(unsigned seq, const char* logPath, PEXCEPTION_POINTERS info)
{
	const char* first = std::strrchr(g_firstDumpPath, '\\');
	if (!first)
		first = std::strrchr(g_firstDumpPath, '/');
	FILE* f = openForAppend(logPath);
	if (f)
	{
		std::fprintf(f, "%s%s\n", CrashHandler::ENDED_LINE, first ? first + 1 : g_firstDumpPath);
		std::fclose(f);
		std::snprintf(g_endLogPath, sizeof(g_endLogPath), "%s", logPath);
	}
	char path[CRASH_PATH];
	path[0] = '\0';
	if (writeMiniDump(seq, info, path))
		std::snprintf(g_endDumpPath, sizeof(g_endDumpPath), "%s", path);
	else if (path[0] != '\0')
	{
		wchar_t widePath[WIDE_PATH];
		toWidePath(path, widePath);
		DeleteFileW(widePath);
	}
	g_endDone = true;
}

// Another thread that failed at the same time may still be writing the ending
// error's files. The process must not end, nor write another dump, before that.
void waitForEnding(int maxMs)
{
	for (int ms = 0; ms < maxMs && !g_endDone && g_dumpThread != GetCurrentThreadId(); ms += 10)
		Sleep(10);
}

// An error that nothing handled. Its log and dump exist already when it is the
// run's first error.
void writeEndingException(PEXCEPTION_POINTERS info);

// The error this thread's vectored handler saw last, when it is still being
// handled: its record then lies on this thread's stack, under the frames in use.
bool seenErrorInFlight()
{
	const char here = 0;
	const char* record = (const char*)t_seen.record;
	return t_seen.id != 0 && record > &here
		&& record + sizeof(EXCEPTION_RECORD) <= (const char*)((NT_TIB*)NtCurrentTeb())->StackBase
		&& sameError(*t_seen.record, t_seen.copy);
}

#endif // _WIN32

// `seqOut` and `pathOut` (1400 chars), when given, receive the log's number and path.
FILE* openCrashFile(unsigned* seqOut = nullptr, char* pathOut = nullptr)
{
	const unsigned seq = g_fileSeq.fetch_add(1, std::memory_order_relaxed);
	if (seqOut)
		*seqOut = seq;

	char filePath[1400];
	makeCrashPath(filePath, sizeof(filePath), seq, "log");
	if (pathOut)
		std::strcpy(pathOut, filePath);

	FILE* f = openForAppend(filePath);
	if (!f)
		return nullptr;

	const auto now = std::chrono::system_clock::now();
	const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()) % 1000;
	const std::time_t tt = std::chrono::system_clock::to_time_t(now);
	std::tm lt{};
	localtime_safe(tt, lt);

	char timeBuf[64];
	std::strftime(timeBuf, sizeof(timeBuf), "%Y-%m-%d %H:%M:%S", &lt);

	std::fprintf(f, "==== Crash/Log ====\n");
	std::fprintf(f, "Time: %s.%03lld\n", timeBuf, (long long)ms.count());
#ifdef _WIN32
	writeBuildIdentity(f);
#else
	std::fprintf(f, "Version: %s%s\n", OPENXCOM_VERSION_SHORT, OPENXCOM_VERSION_GIT);
	std::fprintf(f, "Compiled: %s %s\n", __DATE__, __TIME__);
#endif
	// Active mods at crash time (issue #124: needed to reproduce mod-specific
	// crashes; a minidump does not record the game's mod list).
	std::fprintf(f, "Mods: %s\n", g_modList);
	return f;
}

#ifdef _WIN32
static bool isErrorSeverity(DWORD code)
{
	// NTSTATUS severity: 00=success, 01=informational, 10=warning, 11=error
	return ((code >> 30) == 3);
}

static bool isNoiseException(DWORD code)
{
	switch (code)
	{
	case 0x40010006:
		return true; // DBG_PRINTEXCEPTION_C (OutputDebugString / DBGPRINT)
	case 0x406D1388:
		return true; // MSVC thread naming exception
	case 0x80000003:
		return true; // breakpoint
	case 0x80000004:
		return true; // single-step
	case 0xE06D7363:
		return true; // MSVC C++ EH (thrown-and-caught std/other exceptions - noise first-chance)
	default:
		return false;
	}
}

LONG WINAPI vectoredHandler(PEXCEPTION_POINTERS info)
{
	const DWORD code = info->ExceptionRecord->ExceptionCode;

	// IMPORTANT: Don't treat debug/info/warning exceptions as crashes.
	// VEH sees *everything* (first-chance too).
	if (isNoiseException(code) || !isErrorSeverity(code))
		return EXCEPTION_CONTINUE_SEARCH;

	unsigned seq = 0; // shared between the .log and the .dmp
	char logPath[CRASH_PATH];
	const unsigned times = countError(((unsigned long long)code << 32) ^ (size_t)info->ExceptionRecord->ExceptionAddress);
	FILE* f = times <= SAME_ERROR_FILES || !g_dumpWritten ? openCrashFile(&seq, logPath) : nullptr; // the first one gets the dump below
	if (f)
	{
		void* addr = info->ExceptionRecord->ExceptionAddress;
		std::fprintf(f, "SEH exception (VEH, first-chance). Code = 0x%08lX at %s\n",
			code, formatAddress(addr).c_str());
		writeStackWalk(f, info->ContextRecord);
		std::fclose(f);
	}

	// issue #124: ALWAYS capture a minidump here, for ANY exception we just wrote a
	// crash log for (i.e. any error-severity, non-noise, non-C++-EH exception). This
	// used to be gated by a hand-maintained "fatal code" whitelist, so codes off the
	// list - most importantly heap corruption (0xC0000374) - produced a .log but NO
	// .dmp, and if the crash then fast-failed before the unhandled filter ran, no
	// dump was ever written. The error may still be handled (the C++ runtime does that
	// for a type check on a freed object); the g_dumpWritten one-shot bounds us to one
	// dump here, and the error that ends the game later gets its own, see writeEnding.
	// (True __fastfail / int 0x29 bypasses user-mode dispatch entirely -
	// neither this VEH nor the unhandled filter sees it - and can only be captured
	// via WER LocalDumps; that is a per-machine setup, not something this code can do.)
	//
	// An error inside the dump writer, or one that writeActiveException throws again, is not a new one.
	if (g_dumpThread != GetCurrentThreadId() && g_terminating != GetCurrentThreadId())
	{
		t_seen.id = ++g_seenCount;
		t_seen.seq = seq;
		t_seen.record = info->ExceptionRecord;
		t_seen.context = info->ContextRecord;
		t_seen.copy = *info->ExceptionRecord;
		std::strcpy(t_seen.logPath, f ? logPath : "");
	}
	tryWriteMiniDumpOnce(seq, info, t_seen.id);

	// Windows ends the process itself for damaged heap memory: no later handler runs.
	if (code == 0xC0000374)
		writeEndingException(info);

	return EXCEPTION_CONTINUE_SEARCH;
}

static LONG WINAPI unhandledFilter(PEXCEPTION_POINTERS info)
{
	// This runs when the process is actually going to crash (unhandled exception).
	unsigned seq = 0;
	FILE* f = openCrashFile(&seq);
	if (f)
	{
		const DWORD code = info->ExceptionRecord->ExceptionCode;
		void* addr = info->ExceptionRecord->ExceptionAddress;
		std::fprintf(f, "UNHANDLED SEH (fatal). Code = 0x%08lX at %s\n",
			code, formatAddress(addr).c_str());
		writeStackWalk(f, info->ContextRecord);
		std::fclose(f);
	}

	tryWriteMiniDumpOnce(seq, info, 0);

	return EXCEPTION_EXECUTE_HANDLER;
}

void writeEndingException(PEXCEPTION_POINTERS info)
{
	if (!g_dumpWritten)
		return;
	const bool seen = t_seen.id != 0 && t_seen.record == info->ExceptionRecord
		&& sameError(*info->ExceptionRecord, t_seen.copy);
	if (seen && t_seen.id == g_firstErrorId)
	{
		// The first error is the one that ends the game: it has its pair. An error that
		// another thread logged since is of the same moment: when it ends the game too,
		// it gets its pair now.
		if (g_seenCount > t_seen.id)
			waitForEnding(3000);
		if (g_endWritten.exchange(true))
			waitForEnding(10000);
		g_endDone = true;
		return;
	}
	if (g_endWritten.exchange(true))
	{
		waitForEnding(10000);
		return;
	}
	if (seen && t_seen.logPath[0] != '\0')
	{
		writeEnding(t_seen.seq, t_seen.logPath, info);
		return;
	}
	// a C++ error, which the vectored handler does not log, or one that has come too often to get its log there
	unsigned seq = 0;
	char logPath[CRASH_PATH];
	FILE* f = openCrashFile(&seq, logPath);
	if (f)
	{
		std::fprintf(f, "UNHANDLED exception (fatal). Code = 0x%08lX at %s\n",
			info->ExceptionRecord->ExceptionCode, formatAddress(info->ExceptionRecord->ExceptionAddress).c_str());
		writeStackWalk(f, info->ContextRecord);
		std::fclose(f);
	}
	writeEnding(seq, logPath, info);
}

LONG mainThreadFilter(PEXCEPTION_POINTERS info)
{
	writeEndingException(info);
	return EXCEPTION_CONTINUE_SEARCH;
}

#else  // POSIX side

void writeStackTrace(FILE* f)
{
	void* frames[64];
	int n = backtrace(frames, 64);
	if (n <= 0)
		return;

	char** symbols = backtrace_symbols(frames, n);
	if (!symbols)
		return;

	std::fprintf(f, "\nStack trace (%d frames):\n", n);
	for (int i = 0; i < n; ++i)
	{
		std::fprintf(f, "#%02d %s\n", i, symbols[i]);
	}

	std::free(symbols);
}

void signalHandler(int sig)
{
	FILE* f = openCrashFile();
	if (f)
	{
		std::fprintf(f, "Received signal %d\n", sig);
		writeStackTrace(f);
		std::fclose(f);
	}
	_exit(1);
}
#endif // _WIN32 / POSIX

// Writes the C++ error being handled now into f. False when there is none.
bool writeActiveException(FILE* f)
{
	bool hadActiveException = false;
	try
	{
		std::exception_ptr p = std::current_exception();
		if (p)
		{
			hadActiveException = true;
			try
			{
				std::rethrow_exception(p);
			}
			catch (const std::exception& e)
			{
				std::fprintf(f, "Unhandled C++ exception: %s\n", e.what());
			}
			catch (...)
			{
				std::fprintf(f, "Unhandled non-std C++ exception.\n");
			}
		}
	}
	catch (...)
	{
		std::fprintf(f, "Exception inside terminateHandler.\n");
	}
	return hadActiveException;
}

#ifdef _WIN32
// One thread ends the game: false when this one does already. Another thread
// waits here for that, so that it does not cut off the files.
bool beginTerminating()
{
	DWORD thread = 0;
	if (g_terminating.compare_exchange_strong(thread, GetCurrentThreadId()))
		return true;
	if (thread != GetCurrentThreadId())
		Sleep(INFINITE);
	return false;
}

// The dump of an error that the C++ runtime ends the game for, after its log
// (`seq`, `logPath`) is closed.
void dumpRuntimeEnd(unsigned seq, const char* logPath)
{
	if (seenErrorInFlight())
	{
		// the C++ runtime gave up while it was looking for a handler of that error
		EXCEPTION_POINTERS info = {t_seen.record, t_seen.context};
		writeEndingException(&info);
	}
	else if (!g_dumpWritten)
		tryWriteMiniDumpOnce(seq, nullptr, 0);
	else if (!g_endWritten.exchange(true))
		writeEnding(seq, logPath, nullptr);
	else
		waitForEnding(10000);
}

// abort() ends the process with a fast fail that no other handler here sees. A
// pure virtual call ends in it, and so does std::terminate on every thread but
// the main one (std::set_terminate holds for one thread on Windows).
void abortHandler(int)
{
	if (!beginTerminating())
		return; // terminateHandler has written its files
	unsigned seq = 0;
	char logPath[CRASH_PATH];
	FILE* f = openCrashFile(&seq, logPath);
	if (f)
	{
		if (!writeActiveException(f))
			std::fprintf(f, "abort() called (a pure virtual call ends here too).\n");
		CONTEXT context;
		RtlCaptureContext(&context);
		writeStackWalk(f, &context);
		std::fclose(f);
	}
	dumpRuntimeEnd(seq, logPath);
}
#endif

void terminateHandler()
{
	unsigned seq = 0;
	char logPath[1400];
	FILE* f = openCrashFile(&seq, logPath);
	if (!f)
	{
		std::abort();
	}

#ifdef _WIN32
	beginTerminating();
#endif
	const bool hadActiveException = writeActiveException(f);
	if (!hadActiveException)
		std::fprintf(f, "std::terminate called (no active exception).\n");

#ifdef _WIN32
	std::fclose(f);
	// Backstop dump only for a real unhandled C++ exception, or a memory error that
	// is still being handled. A "no active exception" std::terminate is how the game
	// exits normally, so dumping there would litter a minidump on every clean shutdown.
	if (hadActiveException || seenErrorInFlight())
		dumpRuntimeEnd(seq, logPath);
#else
	writeStackTrace(f);
	std::fclose(f);
#endif

	std::abort();
}

} // anonymous namespace

namespace CrashHandler
{
void install()
{
	initLogDir();

#ifdef _WIN32
	initSymbols();

	// Log only real crashes as "unhandled"
	SetUnhandledExceptionFilter(unhandledFilter);

	// Optional: keep VEH for extra visibility, but now filtered (won't spam with 0x40010006).
	AddVectoredExceptionHandler(1, vectoredHandler);

	signal(SIGABRT, abortHandler);

	// Room on the main thread's stack for the handlers above when it has run out.
	// Looked up by name: 32-bit Windows XP does not have it.
	typedef BOOL (WINAPI *StackGuarantee)(PULONG);
	const StackGuarantee guarantee = (StackGuarantee)GetProcAddress(GetModuleHandleA("kernel32.dll"), "SetThreadStackGuarantee");
	ULONG room = 128 * 1024;
	if (guarantee)
		guarantee(&room);
#else
	signal(SIGSEGV, signalHandler);
	signal(SIGABRT, signalHandler);
#endif

	std::set_terminate(terminateHandler);
}

int guard(int (*game)(int, char**), int argc, char** argv)
{
#ifdef _MSC_VER
	__try
	{
		return game(argc, argv);
	}
	__except (mainThreadFilter(GetExceptionInformation()))
	{
		return EXIT_FAILURE; // not reached: the filter always passes the error on
	}
#else
	return game(argc, argv);
#endif
}

#ifdef _WIN32
void endingError(void* exceptionPointers)
{
	if (exceptionPointers)
		writeEndingException((PEXCEPTION_POINTERS)exceptionPointers);
}

std::string firstErrorDump() { return g_endLogPath[0] ? g_firstDumpPath : ""; }
std::string endingErrorLog() { return g_endLogPath; }
std::string endingErrorDump() { return g_endDumpPath; }
#else
void endingError(void*) {}
std::string firstErrorDump() { return std::string(); }
std::string endingErrorLog() { return std::string(); }
std::string endingErrorDump() { return std::string(); }
#endif

void log(const std::string& message)
{
	FILE* f = openCrashFile();
	if (!f)
		return;

	std::fprintf(f, "%s\n", message.c_str());

#ifndef _WIN32
	writeStackTrace(f);
#endif

	std::fclose(f);
}

void logError(const char* file, int line, const std::string& message)
{
	const std::string text = std::string(file) + ":" + std::to_string(line) + ": " + message;
	const unsigned times = countError(std::hash<std::string>()(text));
	if (times <= SAME_ERROR_FILES)
		log(text);

	using namespace OpenXcom;
	unsigned power = times;
	while (power % 10 == 0)
		power /= 10;
	if (power == 1)
	{
		Log(LOG_ERROR) << "[crash-log] " << text.substr(text.find_last_of("/\\", std::strlen(file)) + 1)
			<< (times > 1 ? " (" + std::to_string(times) + " times in this run)" : "");
	}
}

void setModList(const std::string& mods)
{
	// Copy into the fixed buffer the crash writer reads. Bounded, no allocation,
	// so it is safe to call on the main thread whenever the mod set changes.
	size_t n = mods.size();
	if (n >= sizeof(g_modList))
		n = sizeof(g_modList) - 1;
	std::memcpy(g_modList, mods.data(), n);
	g_modList[n] = '\0';
}

std::string logDirectory()
{
	initLogDir();
	return std::string(g_logDir);
}
}
