// Same console launcher for vpp.exe and the double-click Studio entry.
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static BOOL WINAPI on_control(DWORD event) {
    // The console also delivers Ctrl+C to Python, which drains the simulator.
    return event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT;
}

static int failed(const wchar_t *message) {
    fwprintf(stderr, L"%ls (Windows error %lu)\n", message, GetLastError());
    return 1;
}

int wmain(int argc, wchar_t **argv) {
    static wchar_t root[32768], python[32768], command[32768];
    DWORD length = GetModuleFileNameW(NULL, root, 32768);
    if (!length || length >= 32768) return failed(L"Cannot locate Studio");
    wchar_t *slash = wcsrchr(root, L'\\');
    if (!slash) return 1;
    *slash = 0;
    // Keep the argument tail verbatim, including quoted paths and JSON.
    const wchar_t *tail = GetCommandLineW();
    int quoted = 0;
    for (; *tail; ++tail) {
        if (*tail == L'"') quoted = !quoted;
        if (!quoted && (*tail == L' ' || *tail == L'\t')) break;
    }
    if (argc == 1) tail = L" studio";
    if (swprintf(python, 32768, L"%ls\\runtime\\python\\python.exe", root) < 0 ||
        swprintf(command, 32768, L"\"%ls\" -X utf8 -B -u \"%ls\\tools\\cli\\vpp_dev.py\"%ls",
                 python, root, tail) < 0) return failed(L"Command too long");

    HANDLE job = CreateJobObjectW(NULL, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!job || !SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof limits))
        return failed(L"Cannot create Studio process group");
    SetConsoleCtrlHandler(on_control, TRUE);
    STARTUPINFOW startup = {0};
    startup.cb = sizeof startup;
    PROCESS_INFORMATION process;
    if (!CreateProcessW(python, command, NULL, NULL, TRUE, CREATE_SUSPENDED, NULL, NULL, &startup, &process))
        return failed(L"Cannot launch bundled Python. Extract the full Studio ZIP first");
    if (!AssignProcessToJobObject(job, process.hProcess) || ResumeThread(process.hThread) == (DWORD)-1) {
        TerminateProcess(process.hProcess, 1);
        return failed(L"Cannot start Studio");
    }
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD status = 1;
    GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    CloseHandle(job);
    return (int)status;
}
