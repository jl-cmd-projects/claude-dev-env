package daemon

import (
	"os/exec"
	"testing"
)

func TestWindowsProcessHelpersHideConsole(t *testing.T) {
	const createNoWindow = 0x08000000
	const detachedProcess = 0x00000008

	detached := exec.Command("cmd.exe")
	configureDetachedProcess(detached)
	if detached.SysProcAttr == nil || !detached.SysProcAttr.HideWindow {
		t.Fatalf("expected HideWindow=true on daemon launch, got %+v", detached.SysProcAttr)
	}
	if detached.SysProcAttr.CreationFlags&createNoWindow == 0 {
		t.Fatalf("expected CREATE_NO_WINDOW on daemon launch, got flags=%#x", detached.SysProcAttr.CreationFlags)
	}
	if detached.SysProcAttr.CreationFlags&detachedProcess != 0 {
		t.Fatalf("expected DETACHED_PROCESS unset on daemon launch, got flags=%#x", detached.SysProcAttr.CreationFlags)
	}

	child := exec.Command("python.exe")
	HideSubprocessWindow(child)
	if child.SysProcAttr == nil || !child.SysProcAttr.HideWindow || child.SysProcAttr.CreationFlags&createNoWindow == 0 {
		t.Fatalf("expected HideWindow and CREATE_NO_WINDOW on subprocess, got %+v", child.SysProcAttr)
	}
}
