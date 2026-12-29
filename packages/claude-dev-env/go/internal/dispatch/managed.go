package dispatch

import (
	"encoding/json"
	"os"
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

func isBMPMagic(path string) bool {
	f, err := os.Open(path)
	if err != nil {
		return false
	}
	defer f.Close()
	var magic [2]byte
	n, _ := f.Read(magic[:])
	return n == 2 && magic[0] == 'B' && magic[1] == 'M'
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
	if isBMPMagic(path) {
		return true
	}
	return !policy.CheckImageRead(path).Blocked
}
