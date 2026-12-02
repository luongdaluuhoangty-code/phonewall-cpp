// CrashHandler.cpp — khi PhoneWall bị tắt đột ngột: ghi crash_log.txt (lỗi gì, ở hàm nào, dòng nào)
// + crash.dmp cạnh PhoneWall.exe để gửi cho người sửa.
#include "CrashHandler.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QMutex>
#include <QTextStream>

#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <exception>

#ifdef _WIN32
#include <windows.h>
#include <dbghelp.h>

namespace {
wchar_t g_logPath[MAX_PATH];
wchar_t g_dumpPath[MAX_PATH];
volatile LONG g_inCrash = 0;

void writeLine(HANDLE f, const char *s)
{
    DWORD n;
    WriteFile(f, s, DWORD(strlen(s)), &n, nullptr);
    WriteFile(f, "\r\n", 2, &n, nullptr);
}

void writeStack(HANDLE f, CONTEXT *ctx)
{
    HANDLE proc = GetCurrentProcess(), thread = GetCurrentThread();
    SymSetOptions(SYMOPT_LOAD_LINES | SYMOPT_UNDNAME | SYMOPT_DEFERRED_LOADS);
    SymInitialize(proc, nullptr, TRUE);
    STACKFRAME64 sf = {};
    DWORD machine = IMAGE_FILE_MACHINE_AMD64;
    sf.AddrPC.Offset = ctx->Rip;
    sf.AddrFrame.Offset = ctx->Rbp;
    sf.AddrStack.Offset = ctx->Rsp;
    sf.AddrPC.Mode = sf.AddrFrame.Mode = sf.AddrStack.Mode = AddrModeFlat;
    char buf[1024];
    for (int i = 0; i < 40; ++i) {
        if (!StackWalk64(machine, proc, thread, &sf, ctx, nullptr, SymFunctionTableAccess64, SymGetModuleBase64, nullptr))
            break;
        const DWORD64 addr = sf.AddrPC.Offset;
        if (!addr)
            break;
        char symBuf[sizeof(SYMBOL_INFO) + 256] = {};
        auto *sym = reinterpret_cast<SYMBOL_INFO *>(symBuf);
        sym->SizeOfStruct = sizeof(SYMBOL_INFO);
        sym->MaxNameLen = 255;
        DWORD64 disp = 0;
        IMAGEHLP_LINE64 line = {};
        line.SizeOfStruct = sizeof(line);
        DWORD ldisp = 0;
        char modName[MAX_PATH] = "?";
        const DWORD64 base = SymGetModuleBase64(proc, addr);
        if (base)
            GetModuleFileNameA(HMODULE(base), modName, MAX_PATH);
        const char *mod = strrchr(modName, '\\') ? strrchr(modName, '\\') + 1 : modName;
        const bool hasSym = SymFromAddr(proc, addr, &disp, sym);
        const bool hasLine = SymGetLineFromAddr64(proc, addr, &ldisp, &line);
        snprintf(buf, sizeof(buf), "  #%02d %s!%s +0x%llx  %s:%lu", i, mod, hasSym ? sym->Name : "?",
                 (unsigned long long)(base ? addr - base : addr),
                 hasLine ? (strrchr(line.FileName, '\\') ? strrchr(line.FileName, '\\') + 1 : line.FileName) : "",
                 hasLine ? line.LineNumber : 0UL);
        writeLine(f, buf);
    }
}

void report(EXCEPTION_POINTERS *ep, const char *what)
{
    if (InterlockedExchange(&g_inCrash, 1))
        return;                                       // lỗi chồng lỗi: chỉ ghi lần đầu
    HANDLE f = CreateFileW(g_logPath, FILE_APPEND_DATA, FILE_SHARE_READ, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (f != INVALID_HANDLE_VALUE) {
        SYSTEMTIME t;
        GetLocalTime(&t);
        char buf[512];
        snprintf(buf, sizeof(buf), "===== PhoneWall bị tắt %04d-%02d-%02d %02d:%02d:%02d · luồng %lu =====", t.wYear, t.wMonth,
                 t.wDay, t.wHour, t.wMinute, t.wSecond, GetCurrentThreadId());
        writeLine(f, buf);
        writeLine(f, what);
        if (ep) {
            snprintf(buf, sizeof(buf), "Mã lỗi 0x%08lX tại %p", ep->ExceptionRecord->ExceptionCode,
                     ep->ExceptionRecord->ExceptionAddress);
            writeLine(f, buf);
            CONTEXT ctx = *ep->ContextRecord;
            writeStack(f, &ctx);
        } else {
            CONTEXT ctx;
            RtlCaptureContext(&ctx);
            writeStack(f, &ctx);
        }
        writeLine(f, "");
        CloseHandle(f);
    }
    HANDLE d = CreateFileW(g_dumpPath, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (d != INVALID_HANDLE_VALUE) {
        MINIDUMP_EXCEPTION_INFORMATION mei = {GetCurrentThreadId(), ep, FALSE};
        MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), d, MiniDumpWithThreadInfo,
                          ep ? &mei : nullptr, nullptr, nullptr);
        CloseHandle(d);
    }
}

LONG WINAPI onException(EXCEPTION_POINTERS *ep)
{
    report(ep, "Lỗi truy cập bộ nhớ / lỗi hệ thống");
    return EXCEPTION_EXECUTE_HANDLER;
}

void onTerminate()
{
    char buf[400] = "std::terminate (lỗi C++ không được bắt)";
    if (auto e = std::current_exception()) {
        try {
            std::rethrow_exception(e);
        } catch (const std::exception &ex) {
            snprintf(buf, sizeof(buf), "std::terminate: %s", ex.what());
        } catch (...) {
        }
    }
    report(nullptr, buf);
    TerminateProcess(GetCurrentProcess(), 3);
}

void onAbort(int)
{
    report(nullptr, "abort() (thường do Qt báo lỗi nặng - xem logs/qt.log)");
    TerminateProcess(GetCurrentProcess(), 3);
}

void onPureCall() { report(nullptr, "pure virtual call"); TerminateProcess(GetCurrentProcess(), 3); }

void onInvalidParam(const wchar_t *, const wchar_t *, const wchar_t *, unsigned, uintptr_t)
{
    report(nullptr, "invalid parameter (CRT)");
    TerminateProcess(GetCurrentProcess(), 3);
}
} // namespace
#endif

namespace {
QMutex g_qtLogMtx;
QString g_qtLog;
int g_qtLines = 0;

void qtMessage(QtMsgType type, const QMessageLogContext &, const QString &msg)
{
    if (type == QtDebugMsg || type == QtInfoMsg)
        return;
    QMutexLocker l(&g_qtLogMtx);
    if (++g_qtLines > 5000)                         // không để file phình to
        return;
    QFile f(g_qtLog);
    if (f.open(QIODevice::Append | QIODevice::Text)) {
        static const char *names[] = {"debug", "warning", "critical", "fatal", "info"};
        QTextStream(&f) << QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss ")
                        << names[std::min<int>(type, 4)] << ": " << msg << "\n";
    }
#ifdef _WIN32
    if (type == QtFatalMsg)
        report(nullptr, ("Qt fatal: " + msg.left(300)).toLocal8Bit().constData());
#endif
}
} // namespace

void CrashHandler::install()
{
    const QString dir = QCoreApplication::applicationDirPath();
    QDir().mkpath(dir + "/logs");
    g_qtLog = dir + "/logs/qt.log";
    qInstallMessageHandler(qtMessage);
#ifdef _WIN32
    QDir::toNativeSeparators(dir + "/crash_log.txt").toWCharArray(g_logPath);
    QDir::toNativeSeparators(dir + "/crash.dmp").toWCharArray(g_dumpPath);
    SetUnhandledExceptionFilter(onException);
    std::set_terminate(onTerminate);
    signal(SIGABRT, onAbort);
    _set_purecall_handler(onPureCall);
    _set_invalid_parameter_handler(onInvalidParam);
    _set_abort_behavior(0, _WRITE_ABORT_MSG | _CALL_REPORTFAULT);
#endif
}
