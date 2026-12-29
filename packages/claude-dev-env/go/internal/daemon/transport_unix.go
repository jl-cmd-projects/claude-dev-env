//go:build !windows

package daemon

import (
	"net"
	"os"
	"os/exec"
	"syscall"
)

func listenTransport(stateDir string, useTCP bool) (net.Listener, Endpoint, error) {
	if useTCP {
		return listenLoopbackTCP()
	}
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
