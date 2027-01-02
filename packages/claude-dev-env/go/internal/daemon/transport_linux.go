package daemon

import (
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"syscall"
	"time"
)

func listenTransport(stateDir string, useTCP bool) (net.Listener, Endpoint, error) {
	if useTCP {
		return listenLoopbackTCP()
	}
	removeDeadSockets(stateDir)
	sockPath := socketFilePath(stateDir)
	_ = os.Remove(sockPath)
	ln, err := net.Listen("unix", sockPath)
	if err != nil {
		return listenLoopbackTCP()
	}
	_ = os.Chmod(sockPath, 0o600)
	return ln, Endpoint{
		Network: "unix",
		Address: sockPath,
		PID:     os.Getpid(),
	}, nil
}

func listenLoopbackTCP() (net.Listener, Endpoint, error) {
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
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
}

func HideSubprocessWindow(cmd *exec.Cmd) {}

func openProcessWatcher(pid int) (func(time.Duration) error, func()) {
	waitFn := func(remaining time.Duration) error {
		deadline := time.Now().Add(remaining)
		for {
			err := syscall.Kill(pid, 0)
			if errors.Is(err, syscall.ESRCH) {
				return nil
			}
			if errors.Is(err, syscall.EPERM) {
				return fmt.Errorf("permission denied checking daemon pid %d: %w", pid, err)
			}
			if err != nil {
				return fmt.Errorf("check daemon pid %d: %w", pid, err)
			}
			if !time.Now().Before(deadline) {
				return fmt.Errorf("timed out waiting for daemon pid %d to exit", pid)
			}
			time.Sleep(10 * time.Millisecond)
		}
	}
	return waitFn, nil
}
