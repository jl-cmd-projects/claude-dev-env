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

const maxCallDuration = 30 * time.Minute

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
	retired  []Endpoint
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

func newSocketFilePath(stateDir string) string {
	return filepath.Join(stateDir, fmt.Sprintf("cde-hooks.%d.sock", time.Now().UnixNano()))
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
	s.retired = takeRetiredEndpoints(s.StateDir)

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
	go s.keepRetiredServersOpen()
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
	_ = conn.SetDeadline(time.Now().Add(maxCallDuration))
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
	return readEndpointFile(endpointFilePath(stateDir))
}

func readEndpointFile(path string) (Endpoint, error) {
	raw, err := os.ReadFile(path)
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

func Retire(stateDir string) error {
	retiredPath := filepath.Join(stateDir, fmt.Sprintf("retired.%d.json", time.Now().UnixNano()))
	err := os.Rename(endpointFilePath(stateDir), retiredPath)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	return err
}

func takeRetiredEndpoints(stateDir string) []Endpoint {
	retiredPaths, _ := filepath.Glob(filepath.Join(stateDir, "retired.*.json"))
	var retired []Endpoint
	for _, path := range retiredPaths {
		if ep, err := readEndpointFile(path); err == nil {
			retired = append(retired, ep)
		}
		_ = os.Remove(path)
	}
	return retired
}

func (s *Server) keepRetiredServersOpen() {
	interval := s.IdleTimeout / 3
	for waited := time.Duration(0); len(s.retired) > 0 && waited < maxCallDuration; waited += interval {
		for _, ep := range s.retired {
			_, _ = CallEndpoint(ep, Request{Action: "ping"}, 3*time.Second)
		}
		select {
		case <-s.stopCh:
			return
		case <-time.After(interval):
		}
	}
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
	var release func()
	defer func() {
		if release != nil {
			release()
		}
	}()
	started := false
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if resp, err := Call(stateDir, req, timeout); err == nil || WasRequestSent(err) {
			return resp, err
		}
		if !started {
			if unlock, ok := acquireStartLock(stateDir); ok {
				release = unlock
				if resp, err := Call(stateDir, req, timeout); err == nil || WasRequestSent(err) {
					return resp, err
				}
				if err := startDetached(binaryPath, stateDir); err != nil {
					return Response{}, err
				}
				started = true
			}
		}
		time.Sleep(10 * time.Millisecond)
	}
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
