package daemon

import (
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

func configureDetachedProcess(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: 0x00000008 | 0x00000200,
	}
}

func waitProcessExit(pid int, timeout time.Duration) {
	const processSynchronize = 0x00100000
	handle, err := syscall.OpenProcess(processSynchronize, false, uint32(pid))
	if err != nil {
		return
	}
	defer syscall.CloseHandle(handle)
	waitMs := uint32(timeout / time.Millisecond)
	if waitMs == 0 {
		waitMs = 1
	}
	_, _ = syscall.WaitForSingleObject(handle, waitMs)
}
