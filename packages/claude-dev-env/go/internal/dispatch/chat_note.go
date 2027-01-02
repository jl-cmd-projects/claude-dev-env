package dispatch

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"strings"
)

const transcriptTailBytes = 1_000_000

type transcriptEntry struct {
	Message struct {
		ID      string `json:"id"`
		Content []struct {
			Type string `json:"type"`
			ID   string `json:"id"`
			Text string `json:"text"`
		} `json:"content"`
	} `json:"message"`
}

func isSilentCall(transcriptPath, toolUseID string) bool {
	if toolUseID == "" {
		return false
	}
	lines := transcriptTailLines(transcriptPath)
	messageID := ""
	for index := len(lines) - 1; index >= 0 && messageID == ""; index-- {
		if !bytes.Contains(lines[index], []byte(toolUseID)) {
			continue
		}
		var entry transcriptEntry
		if json.Unmarshal(lines[index], &entry) != nil {
			continue
		}
		for _, block := range entry.Message.Content {
			if block.Type == "tool_use" && block.ID == toolUseID {
				messageID = entry.Message.ID
			}
		}
	}
	if messageID == "" {
		return false
	}
	for _, line := range lines {
		if !bytes.Contains(line, []byte(messageID)) {
			continue
		}
		var entry transcriptEntry
		if json.Unmarshal(line, &entry) != nil {
			return false
		}
		for _, block := range entry.Message.Content {
			if entry.Message.ID == messageID && block.Type == "text" && strings.TrimSpace(block.Text) != "" {
				return false
			}
		}
	}
	return 1 == 1
}

func transcriptTailLines(transcriptPath string) [][]byte {
	file, err := os.Open(transcriptPath)
	if err != nil {
		return nil
	}
	defer file.Close()
	if _, err := file.Seek(-transcriptTailBytes, io.SeekEnd); err != nil {
		if _, err := file.Seek(0, io.SeekStart); err != nil {
			return nil
		}
	}
	tail, err := io.ReadAll(file)
	if err != nil {
		return nil
	}
	return bytes.Split(bytes.TrimSpace(tail), []byte("\n"))
}
