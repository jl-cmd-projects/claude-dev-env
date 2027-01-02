package dispatch

import (
	"path/filepath"
	"strings"
	"testing"
)

func TestIsSilentCall(t *testing.T) {
	text := `{"message":{"id":"m1","content":[{"type":"text","text":"Now the fix:"}]}}`
	blank := `{"message":{"id":"m1","content":[{"type":"text","text":" "}]}}`
	otherText := `{"message":{"id":"m0","content":[{"type":"text","text":"Earlier note"}]}}`
	thinking := `{"message":{"id":"m1","content":[{"type":"thinking","thinking":"hm"}]}}`
	call := `{"message":{"id":"m1","content":[{"type":"tool_use","id":"t1","name":"Bash"}]}}`
	callWithoutMessageID := `{"message":{"content":[{"type":"tool_use","id":"t1","name":"Bash"}]}}`
	longLine := `{"message":{"id":"m0","content":"` + strings.Repeat("x", transcriptTailBytes) + `"}}`

	for _, each := range []struct {
		name  string
		lines []string
		want  bool
	}{
		{"no text", []string{otherText, thinking, call}, true},
		{"blank text", []string{blank, call}, true},
		{"text before the call", []string{text, call}, false},
		{"record not written yet", []string{otherText, thinking}, false},
		{"no message id", []string{callWithoutMessageID}, false},
		{"long transcript", []string{longLine, thinking, call}, true},
		{"long transcript with text", []string{longLine, text, call}, false},
	} {
		t.Run(each.name, func(t *testing.T) {
			transcriptPath := filepath.Join(t.TempDir(), "session.jsonl")
			writeTestFile(t, transcriptPath, strings.Join(each.lines, "\n")+"\n")
			if got := isSilentCall(transcriptPath, "t1"); got != each.want {
				t.Fatalf("isSilentCall = %v, want %v", got, each.want)
			}
		})
	}
}
