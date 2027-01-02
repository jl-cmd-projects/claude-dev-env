package dispatch

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"strings"
)

const transcriptTailBytes = 1_000_000

func isSilentCall(transcriptPath, toolUseID string) bool {
	if toolUseID == "" {
		return false
	}
	file, err := os.Open(transcriptPath)
	if err != nil {
		return false
	}
	defer file.Close()
	_, _ = file.Seek(-transcriptTailBytes, io.SeekEnd)
	tail, err := io.ReadAll(file)
	if err != nil {
		return false
	}
	lines := bytes.Split(tail, []byte("\n"))
	messageID := ""
	for index := len(lines) - 1; index >= 0; index-- {
		if !bytes.Contains(lines[index], []byte(toolUseID)) && (messageID == "" || !bytes.Contains(lines[index], []byte(messageID))) {
			continue
		}
		var entry struct {
			Message struct {
				ID      string
				Content []struct{ Type, ID, Text string }
			}
		}
		if json.Unmarshal(lines[index], &entry) != nil {
			return false
		}
		hasText := false
		for _, block := range entry.Message.Content {
			if block.Type == "tool_use" && block.ID == toolUseID {
				messageID = entry.Message.ID
			}
			hasText = hasText || block.Type == "text" && strings.TrimSpace(block.Text) != ""
		}
		if hasText && entry.Message.ID == messageID {
			return false
		}
	}
	return messageID != ""
}
