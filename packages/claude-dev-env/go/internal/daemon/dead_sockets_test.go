package daemon

import (
	"errors"
	"net"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestStartRemovesDeadSockets(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Windows servers listen on TCP")
	}
	parentDir, err := os.MkdirTemp("", "cde")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(parentDir)
	stateDir := filepath.Join(parentDir, "h[1]")
	if err := os.Mkdir(stateDir, 0o700); err != nil {
		t.Fatal(err)
	}
	deadPath, livePath := filepath.Join(stateDir, "cde-hooks.1.sock"), filepath.Join(stateDir, "cde-hooks.2.sock")
	dead, err := net.ListenUnix("unix", &net.UnixAddr{Name: deadPath, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	dead.SetUnlinkOnClose(false)
	_ = dead.Close()
	live, err := net.Listen("unix", livePath)
	if err != nil {
		t.Fatal(err)
	}
	defer live.Close()
	filePath := filepath.Join(stateDir, "cde-hooks.backup.sock")
	if err := os.WriteFile(filePath, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	srv := &Server{StateDir: stateDir}
	if _, err := srv.Start(); err != nil {
		t.Fatal(err)
	}
	defer srv.cleanup()
	if _, err := os.Stat(deadPath); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("the socket of a dead server is still there: %v", err)
	}
	if _, err := os.Stat(livePath); err != nil {
		t.Fatalf("the socket of a live server is gone: %v", err)
	}
	if _, err := os.Stat(filePath); err != nil {
		t.Fatalf("a file that is not a socket is gone: %v", err)
	}
}
