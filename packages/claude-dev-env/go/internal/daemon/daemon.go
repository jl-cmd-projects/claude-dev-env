package daemon

import (
	"bufio"
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync"
	"syscall"
	"time"
)

type Request struct {
	Token     string            `json:"token,omitempty"`
	Action    string            `json:"action,omitempty"`
	Runtime   string            `json:"runtime,omitempty"`
	Event     string            `json:"event,omitempty"`
	Scope     string            `json:"scope,omitempty"`
	ConfigDir string            `json:"config_dir,omitempty"`
	HooksDir  string            `json:"hooks_dir,omitempty"`
	Cwd       string            `json:"cwd,omitempty"`
	Env       map[string]string `json:"env,omitempty"`
	Payload   json.RawMessage   `json:"payload,omitempty"`
}

type Response struct {
	ExitCode int    `json:"exit_code"`
	Stdout   string `json:"stdout,omitempty"`
	Stderr   string `json:"stderr,omitempty"`
}

type Endpoint struct {
	Network      string `json:"network"`
	Address      string `json:"address"`
	Token        string `json:"token,omitempty"`
	PID          int    `json:"pid"`
	GHProxyAddr  string `json:"gh_proxy_addr,omitempty"`
	GHProxyToken string `json:"gh_proxy_token,omitempty"`
}

type Handler func(Request) Response

type Server struct {
	StateDir     string
	UseTCP       bool
	IdleTimeout  time.Duration
	GHProxyAddr  string
	GHProxyToken string
	Handler      Handler

	mu       sync.Mutex
	listener net.Listener
	endpoint Endpoint
	stopCh   chan struct{}
	stopOnce sync.Once
	activity chan struct{}
}

func DefaultStateDir() string {
	if env := os.Getenv("CDE_HOOKS_STATE_DIR"); env != "" {
		return env
	}
	if runtime.GOOS == "windows" {
		if local := os.Getenv("LOCALAPPDATA"); local != "" {
			return filepath.Join(local, "cde-hooks")
		}
	}
	if xdg := os.Getenv("XDG_RUNTIME_DIR"); xdg != "" {
		return filepath.Join(xdg, "cde-hooks")
	}
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return filepath.Join(os.TempDir(), "cde-hooks")
	}
	return filepath.Join(home, ".claude", "state", "cde-hooks")
}

func endpointFilePath(stateDir string) string {
	return filepath.Join(stateDir, "endpoint.json")
}

func socketFilePath(stateDir string) string {
	return filepath.Join(stateDir, fmt.Sprintf("cde-hooks.%d.sock", time.Now().UnixNano()))
}

func removeDeadSockets(stateDir string) {
	entries, _ := os.ReadDir(stateDir)
	for _, entry := range entries {
		isMatch, _ := filepath.Match("cde-hooks*.sock", entry.Name())
		if !isMatch || entry.Type()&os.ModeSocket == 0 {
			continue
		}
		sockPath := filepath.Join(stateDir, entry.Name())
		conn, err := net.DialTimeout("unix", sockPath, time.Second)
		if err == nil {
			_ = conn.Close()
		} else if errors.Is(err, syscall.ECONNREFUSED) {
			_ = os.Remove(sockPath)
		}
	}
}

func generateToken() (string, error) {
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return hex.EncodeToString(buf), nil
}

func (s *Server) Start() (Endpoint, error) {
	if err := os.MkdirAll(s.StateDir, 0o700); err != nil {
		return Endpoint{}, err
	}
	if s.IdleTimeout <= 0 {
		s.IdleTimeout = 15 * time.Minute
	}
	s.stopCh = make(chan struct{})
	s.activity = make(chan struct{}, 1)

	ln, ep, err := listenTransport(s.StateDir, s.UseTCP)
	if err != nil {
		return Endpoint{}, err
	}
	ep.GHProxyAddr = s.GHProxyAddr
	ep.GHProxyToken = s.GHProxyToken
	s.listener = ln
	s.endpoint = ep

	raw, err := json.Marshal(ep)
	if err != nil {
		_ = ln.Close()
		return Endpoint{}, err
	}
	tmpPath := endpointFilePath(s.StateDir) + fmt.Sprintf(".%d.tmp", os.Getpid())
	if err := os.WriteFile(tmpPath, raw, 0o600); err != nil {
		_ = ln.Close()
		return Endpoint{}, err
	}
	if err := os.Rename(tmpPath, endpointFilePath(s.StateDir)); err != nil {
		_ = os.Remove(tmpPath)
		_ = ln.Close()
		return Endpoint{}, err
	}
	return ep, nil
}

func (s *Server) Serve() error {
	defer s.cleanup()
	go s.watchIdle()
	for {
		conn, err := s.listener.Accept()
		if err != nil {
			select {
			case <-s.stopCh:
				return nil
			default:
				return err
			}
		}
		s.touchActivity()
		go s.handleConn(conn)
	}
}

func (s *Server) Stop() {
	s.stopOnce.Do(func() {
		close(s.stopCh)
		if s.listener != nil {
			_ = s.listener.Close()
		}
	})
}

func (s *Server) cleanup() {
	if s.listener != nil {
		_ = s.listener.Close()
	}
	if s.endpoint.Network == "unix" && s.endpoint.Address != "" {
		_ = os.Remove(s.endpoint.Address)
	}
	unlock, ok := acquireStartLock(s.StateDir)
	if !ok {
		return
	}
	defer unlock()
	if cur, err := ReadEndpoint(s.StateDir); err == nil && cur == s.endpoint {
		_ = os.Remove(endpointFilePath(s.StateDir))
	}
}

func (s *Server) touchActivity() {
	select {
	case s.activity <- struct{}{}:
	default:
	}
}

func (s *Server) watchIdle() {
	timer := time.NewTimer(s.IdleTimeout)
	defer timer.Stop()
	for {
		select {
		case <-s.stopCh:
			return
		case <-s.activity:
			if !timer.Stop() {
				select {
				case <-timer.C:
				default:
				}
			}
			timer.Reset(s.IdleTimeout)
		case <-timer.C:
			s.Stop()
			return
		}
	}
}

type requestSentError struct {
	err error
}

func (e requestSentError) Error() string { return e.err.Error() }
func (e requestSentError) Unwrap() error { return e.err }

func WasRequestSent(err error) bool {
	var sent requestSentError
	return errors.As(err, &sent)
}

func (s *Server) handleConn(conn net.Conn) {
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(30 * time.Minute))
	reader := bufio.NewReaderSize(conn, 64*1024)
	line, err := reader.ReadBytes('\n')
	if err != nil && len(line) == 0 {
		return
	}
	var req Request
	if err := json.Unmarshal(line, &req); err != nil {
		writeResponse(conn, Response{ExitCode: 1, Stderr: "invalid daemon request"})
		return
	}
	if s.endpoint.Token != "" {
		if subtle.ConstantTimeCompare([]byte(req.Token), []byte(s.endpoint.Token)) != 1 {
			writeResponse(conn, Response{ExitCode: 1, Stderr: "unauthorized"})
			return
		}
	}
	switch req.Action {
	case "ping":
		writeResponse(conn, Response{ExitCode: 0, Stdout: "pong\n"})
		return
	case "stop":
		writeResponse(conn, Response{ExitCode: 0, Stdout: "stopping\n"})
		go s.Stop()
		return
	}
	resp := Response{}
	if s.Handler != nil {
		resp = s.Handler(req)
	}
	writeResponse(conn, resp)
}

func writeResponse(conn net.Conn, resp Response) {
	raw, err := json.Marshal(resp)
	if err != nil {
		return
	}
	_, _ = conn.Write(append(raw, '\n'))
}

func ReadEndpoint(stateDir string) (Endpoint, error) {
	raw, err := os.ReadFile(endpointFilePath(stateDir))
	if err != nil {
		return Endpoint{}, err
	}
	var ep Endpoint
	if err := json.Unmarshal(raw, &ep); err != nil {
		return Endpoint{}, err
	}
	if ep.Network == "" || ep.Address == "" {
		return Endpoint{}, errors.New("incomplete endpoint")
	}
	return ep, nil
}

func CallEndpoint(ep Endpoint, req Request, timeout time.Duration) (Response, error) {
	if timeout <= 0 {
		timeout = 10 * time.Second
	}
	conn, err := net.DialTimeout(ep.Network, ep.Address, timeout)
	if err != nil {
		return Response{}, err
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(timeout))
	req.Token = ep.Token
	encoded, err := json.Marshal(req)
	if err != nil {
		return Response{}, err
	}
	if _, err := conn.Write(append(encoded, '\n')); err != nil {
		return Response{}, err
	}
	reader := bufio.NewReaderSize(conn, 64*1024)
	line, err := reader.ReadBytes('\n')
	if err != nil && len(line) == 0 {
		return Response{}, requestSentError{err: err}
	}
	var resp Response
	if err := json.Unmarshal(line, &resp); err != nil {
		return Response{}, requestSentError{err: err}
	}
	return resp, nil
}

func Call(stateDir string, req Request, timeout time.Duration) (Response, error) {
	ep, err := ReadEndpoint(stateDir)
	if err != nil {
		return Response{}, err
	}
	return CallEndpoint(ep, req, timeout)
}

func StopAndWait(stateDir string, timeout time.Duration) (Response, error) {
	if timeout <= 0 {
		timeout = 3 * time.Second
	}
	deadline := time.Now().Add(timeout)
	ep, err := ReadEndpoint(stateDir)
	if err != nil {
		return Response{}, err
	}
	var waitExit func(time.Duration) error
	var closeWatcher func()
	if ep.PID > 0 && ep.PID != os.Getpid() {
		waitExit, closeWatcher = openProcessWatcher(ep.PID)
		if closeWatcher != nil {
			defer closeWatcher()
		}
	}
	remaining := time.Until(deadline)
	if remaining <= 0 {
		return Response{}, fmt.Errorf("timed out before sending stop request to daemon pid %d", ep.PID)
	}
	resp, err := CallEndpoint(ep, Request{Action: "stop"}, remaining)
	if err != nil {
		return Response{}, err
	}
	if resp.ExitCode != 0 || waitExit == nil {
		return resp, nil
	}
	if waitErr := waitExit(time.Until(deadline)); waitErr != nil {
		return resp, waitErr
	}
	return resp, nil
}

func Retire(stateDir string, pingInterval time.Duration) error {
	unlock, ok := acquireStartLock(stateDir)
	for deadline := time.Now().Add(2 * startLockStaleAfter); !ok; unlock, ok = acquireStartLock(stateDir) {
		if time.Now().After(deadline) {
			return errors.New("the start lock stayed busy")
		}
		time.Sleep(10 * time.Millisecond)
	}
	ep, err := ReadEndpoint(stateDir)
	removeErr := os.Remove(endpointFilePath(stateDir))
	unlock()
	if removeErr != nil && !errors.Is(removeErr, os.ErrNotExist) {
		return removeErr
	}
	for deadline := time.Now().Add(30 * time.Minute); time.Now().Before(deadline) && (err == nil || WasRequestSent(err)); {
		_, err = CallEndpoint(ep, Request{Action: "ping"}, 3*time.Second)
		time.Sleep(pingInterval)
	}
	return nil
}

const startLockStaleAfter = 10 * time.Second

func startLockPath(stateDir string) string {
	return filepath.Join(stateDir, "serve.lock")
}

func acquireStartLock(stateDir string) (func(), bool) {
	if err := os.MkdirAll(stateDir, 0o700); err != nil {
		return nil, false
	}
	lockPath := startLockPath(stateDir)
	for attempt := 0; attempt < 2; attempt++ {
		f, err := os.OpenFile(lockPath, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		if err == nil {
			_, _ = fmt.Fprintf(f, "%d\n", os.Getpid())
			_ = f.Close()
			var once sync.Once
			return func() { once.Do(func() { _ = os.Remove(lockPath) }) }, true
		}
		if !errors.Is(err, os.ErrExist) {
			return nil, false
		}
		if info, statErr := os.Stat(lockPath); statErr == nil && time.Since(info.ModTime()) > startLockStaleAfter {
			tomb := fmt.Sprintf("%s.stale.%d.%d", lockPath, os.Getpid(), time.Now().UnixNano())
			if os.Rename(lockPath, tomb) == nil {
				_ = os.Remove(tomb)
				continue
			}
		}
		return nil, false
	}
	return nil, false
}

func EnsureAndCall(stateDir string, binaryPath string, req Request, timeout time.Duration) (Response, error) {
	if resp, err := Call(stateDir, req, timeout); err == nil || WasRequestSent(err) {
		return resp, err
	}
	if binaryPath == "" {
		exe, err := os.Executable()
		if err != nil {
			return Response{}, err
		}
		binaryPath = exe
	}
	isServing := func() bool {
		_, err := Call(stateDir, Request{Action: "ping"}, time.Second)
		return err == nil || WasRequestSent(err)
	}
	release := func() {}
	defer func() { release() }()
	started := false
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) && !isServing() {
		if !started {
			if unlock, ok := acquireStartLock(stateDir); ok {
				release = unlock
				if isServing() {
					break
				}
				if err := startDetached(binaryPath, stateDir); err != nil {
					return Response{}, err
				}
				started = true
			}
		}
		time.Sleep(10 * time.Millisecond)
	}
	release()
	return Call(stateDir, req, timeout)
}

func startDetached(binaryPath string, stateDir string) error {
	cmd := exec.Command(binaryPath, "serve", "--state-dir", stateDir)
	cmd.Stdin = nil
	cmd.Stdout = nil
	cmd.Stderr = nil
	configureDetachedProcess(cmd)
	return cmd.Start()
}

func StartWithInput(cmd *exec.Cmd, input []byte) {
	configureDetachedProcess(cmd)
	stdin, err := cmd.StdinPipe()
	if err != nil || cmd.Start() != nil {
		return
	}
	_, _ = stdin.Write(input)
	_ = stdin.Close()
	go cmd.Wait()
}
