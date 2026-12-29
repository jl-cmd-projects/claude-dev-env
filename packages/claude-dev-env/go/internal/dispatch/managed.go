package dispatch

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"cdehooks/internal/policy"
)

var closingCardsKeyword = regexp.MustCompile(`(?i)nocards`)

func ManagedHookIsQuiet(policyName string, payloadBytes []byte) bool {
	var payload map[string]any
	if json.Unmarshal(payloadBytes, &payload) != nil {
		return false
	}
	switch policyName {
	case "read-image":
		return stringField(payload, "tool_name") != "Read" ||
			readImageIsQuiet(stringField(mapField(payload, "tool_input"), "file_path"))
	case "closing-cards":
		prompt := stringField(payload, "prompt")
		return !strings.Contains(prompt, "<system-reminder>") && !closingCardsKeyword.MatchString(prompt)
	default:
		return false
	}
}

func readImageIsQuiet(path string) bool {
	if strings.ContainsRune(path, '\ufffd') {
		return false
	}
	info, err := os.Stat(path)
	if err != nil {
		return os.IsNotExist(err) || os.IsPermission(err)
	}
	if !info.Mode().IsRegular() {
		return false
	}
	if strings.EqualFold(filepath.Ext(path), ".bmp") {
		return true
	}
	return !policy.CheckImageRead(path).Blocked
}
