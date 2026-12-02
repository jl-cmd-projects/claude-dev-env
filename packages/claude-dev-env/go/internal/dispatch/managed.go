package dispatch

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"io"
	"os"
	"regexp"
	"strings"
)

var closingCardsKeyword = regexp.MustCompile(`(?i)nocards`)

func ManagedHookIsQuiet(policy string, payloadBytes []byte) bool {
	var payload map[string]any
	if json.Unmarshal(payloadBytes, &payload) != nil {
		return false
	}
	switch policy {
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
	file, err := os.Open(path)
	if err != nil {
		return os.IsNotExist(err) || os.IsPermission(err)
	}
	defer file.Close()
	var header [24]byte
	n, err := io.ReadFull(file, header[:])
	if err != nil && err != io.EOF && err != io.ErrUnexpectedEOF {
		return false
	}
	switch {
	case n >= 2 && bytes.HasPrefix(header[:], []byte{0xff, 0xd8}):
		return false
	case n >= 24 && bytes.HasPrefix(header[:], []byte("\x89PNG\r\n\x1a\n")):
		return binary.BigEndian.Uint32(header[16:20]) <= 512 && binary.BigEndian.Uint32(header[20:24]) <= 512
	case n >= 10 && (bytes.HasPrefix(header[:], []byte("GIF87a")) || bytes.HasPrefix(header[:], []byte("GIF89a"))):
		return binary.LittleEndian.Uint16(header[6:8]) <= 512 && binary.LittleEndian.Uint16(header[8:10]) <= 512
	default:
		return true
	}
}
