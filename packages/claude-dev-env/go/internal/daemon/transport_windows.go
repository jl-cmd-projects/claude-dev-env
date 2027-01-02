package daemon

import (
	"fmt"
	"math"
	"net"
	"os"
	"os/exec"
	"syscall"
	"time"
)

func listenTransport(stateDir string, useTCP bool) (net.Listener, Endpoint, error) {
	token, err := generateToken()
	if err != nil {
		return nil, Endpoint{}, err
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, Endpoint{}, err
	}
	return ln, Endpoint{
		Network: "tcp",
		Address: ln.Addr().String(),
		Token:   token,
		PID:     os.Getpid(),
	}, nil
}

func ConfigureDetachedProcess(cmd *exec.Cmd) {
	const createNoWindow = 0x08000000
	const createNewProcessGroup = 0x00000200
	cmd.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: createNoWindow | createNewProcessGroup,
	}
}

func HideSubprocessWindow(cmd *exec.Cmd) {
	const createNoWindow = 0x08000000
	cmd.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: createNoWindow,
	}
}

func openProcessWatcher(pid int) (func(time.Duration) error, func()) {
	if pid <= 0 || pid > math.MaxUint32 {
		return func(time.Duration) error { return fmt.Errorf("invalid daemon pid %d", pid) }, nil
	}
	const errorInvalidParameter = syscall.Errno(87)
	handle, err := syscall.OpenProcess(syscall.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		if err == errorInvalidParameter {
			return func(time.Duration) error { return nil }, nil
		}
		return func(time.Duration) error { return fmt.Errorf("open daemon pid %d: %w", pid, err) }, nil
	}
	waitFn := func(remaining time.Duration) error {
		var waitMs uint32
		if remaining > 0 {
			ms := remaining / time.Millisecond
			if ms >= math.MaxUint32 {
				waitMs = math.MaxUint32 - 1
			} else if ms == 0 {
				waitMs = 1
			} else {
				waitMs = uint32(ms)
			}
		}
		status, waitErr := syscall.WaitForSingleObject(handle, waitMs)
		switch status {
		case syscall.WAIT_OBJECT_0:
			return nil
		case syscall.WAIT_TIMEOUT:
			return fmt.Errorf("timed out waiting for daemon pid %d to exit", pid)
		default:
			if waitErr != nil {
				return fmt.Errorf("wait for daemon pid %d: %w", pid, waitErr)
			}
			return fmt.Errorf("unexpected wait status %d for daemon pid %d", status, pid)
		}
	}
	closeFn := func() { _ = syscall.CloseHandle(handle) }
	return waitFn, closeFn
}
