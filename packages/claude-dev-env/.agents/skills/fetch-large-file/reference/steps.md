Back to [the skill](../SKILL.md).

# Steps

1. Read each file's metadata with the connector: id, name, size, and md5. On Google Drive, `get_file_metadata` gives `id`, `name`, `size`, and `md5Checksum`.
2. Run the command with every file. Put the destination folder outside any repository:

   ```bash
   python "${CLAUDE_SKILL_DIR}/scripts/fetch_large_file.py" --destination <work folder> \
     --file <id> <name> <size> <md5> \
     --file <id> <name> <size> <md5>
   ```

3. Read the exit code and do its step:

   | Exit | Meaning | Next step |
   |---|---|---|
   | 0 | Every file fetched and matched its metadata | Go to step 5 |
   | 3 | A host did not answer | Ask the user to allow each printed host once in the environment's Network access setting, then run again |
   | 4 | A file is not shared by link | Ask the user's yes, then set the file to anyone with the link, reader only, with the connector's share tool (`share_file` on Drive). Run again |
   | 5 | A file's size or md5 differs | The partial file is gone. Read the metadata again and run again |
   | 6 | A name holds a path part | Pass the plain file name |

4. On exit 3, when the files are not shared by link yet, ask once for both: the hosts to allow, the yes to share the named files, and that the sharing ends after the download. Say that anyone with the link can download the files while sharing is on.
5. Do each `revoke:` line at once: remove the link sharing with the connector's share tool, then read the file's permissions back (`get_file_permissions` on Drive) and confirm the link entry is gone.

Another store with a direct download address takes `--url-template`, with `{file_id}` where the id goes. The command then checks that address's own host.
