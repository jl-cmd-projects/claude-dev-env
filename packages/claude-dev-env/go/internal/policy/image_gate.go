package policy

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

const MaxImageLongEdge = 512

func CheckImageRead(filePath string) Verdict {
	if filePath == "" {
		return Verdict{}
	}
	w, h, ok := readImageDimensions(filePath)
	if !ok {
		return Verdict{}
	}
	if w <= MaxImageLongEdge && h <= MaxImageLongEdge {
		return Verdict{}
	}
	return Verdict{
		Blocked: true,
		Rule:    "image_read_size_gate",
		Reason: fmt.Sprintf(
			"This image is %dx%d px, over the %d px agent cap. Make a capped copy with `python3 ~/.claude/scripts/agent_image_copy.py %s` and Read that copy.",
			w, h, MaxImageLongEdge, filepath.Base(filePath),
		),
	}
}

func readImageDimensions(filePath string) (int, int, bool) {
	info, err := os.Stat(filePath)
	if err != nil || !info.Mode().IsRegular() {
		return 0, 0, false
	}
	f, err := os.Open(filePath)
	if err != nil {
		return 0, 0, false
	}
	defer f.Close()
	buf := make([]byte, 65536)
	n, _ := f.Read(buf)
	buf = buf[:n]
	if len(buf) >= 24 && bytes.Equal(buf[:8], []byte{0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'}) {
		return int(binary.BigEndian.Uint32(buf[16:20])), int(binary.BigEndian.Uint32(buf[20:24])), true
	}
	if len(buf) >= 10 && (bytes.Equal(buf[:6], []byte("GIF87a")) || bytes.Equal(buf[:6], []byte("GIF89a"))) {
		return int(binary.LittleEndian.Uint16(buf[6:8])), int(binary.LittleEndian.Uint16(buf[8:10])), true
	}
	if len(buf) >= 4 && buf[0] == 0xff && buf[1] == 0xd8 {
		pos := 2
		for pos+4 < len(buf) {
			if buf[pos] != 0xff {
				break
			}
			for pos < len(buf) && buf[pos] == 0xff {
				pos++
			}
			if pos >= len(buf) {
				break
			}
			marker := buf[pos]
			pos++
			if marker == 0xd9 || marker == 0xda {
				break
			}
			if marker == 0x01 || (marker >= 0xd0 && marker <= 0xd8) {
				continue
			}
			if pos+2 > len(buf) {
				break
			}
			segLen := int(binary.BigEndian.Uint16(buf[pos : pos+2]))
			if segLen < 2 || pos+segLen > len(buf) {
				break
			}
			if (marker >= 0xc0 && marker <= 0xc3) || (marker >= 0xc5 && marker <= 0xc7) || (marker >= 0xc9 && marker <= 0xcb) || (marker >= 0xcd && marker <= 0xcf) {
				if pos+7 <= len(buf) {
					h := int(binary.BigEndian.Uint16(buf[pos+3 : pos+5]))
					w := int(binary.BigEndian.Uint16(buf[pos+5 : pos+7]))
					return w, h, true
				}
			}
			pos += segLen
		}
	}
	ext := strings.ToLower(filepath.Ext(filePath))
	if ext == ".bmp" && len(buf) >= 26 && buf[0] == 'B' && buf[1] == 'M' {
		w := int(int32(binary.LittleEndian.Uint32(buf[18:22])))
		h := int(int32(binary.LittleEndian.Uint32(buf[22:26])))
		if h < 0 {
			h = -h
		}
		if w > 0 && h > 0 {
			return w, h, true
		}
	}
	return 0, 0, false
}
