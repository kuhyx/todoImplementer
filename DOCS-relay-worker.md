# A Dart program serves the phone

The program `relay_worker` does this job from 2027-01-02 on.
The folder `packages/phone_relay/lib/src/` holds its code.
`server/todoimpl/relay/program.py` starts it with the server.
`DOCS-native-app-relay.md` shows what it writes for the phone.

## The program asks the server as a page does

- It sends each click of the phone to the server.
- `X-Todoimpl-Via: phone` marks such a click. The server takes it just from this PC.
- It reads each node with `Prefer: built`. So it never gets the board of the last server.
- It sends the last `ETag` too. It gets a `304` for an old node.

## Two pipes join the server and the program

- The first line gives the program the port, the key and the build.
- The end of this pipe stops the program.
- The program prints one line for each change of its state.
- The server shows this line on the board.

## The server runs just one of the two codes

- Two at once would do a click twice.
- The server stops one before it starts the other.
- `<run root>/relay/done.jsonl` holds each click. The two codes share this file.

## The Python code can do the job

- The server runs `worker.py` when it has no program.
- Three fails of the program bring `worker.py` back.
- A new build of the program takes the job back.

## kuhy can run the old code

kuhy can make the file `~/.config/todoimplementer/python_side`.
Then he starts the server again. The server runs the Python code.
We drop the Python code after 2027-01-23.

## You can test the program on its own

- You set `TODOIMPL_RELAY_NAMESPACE=sandbox/NAME`. This gives the program its own tree.
- You set `TODOIMPL_HOME` to a new folder.
- You send the program its first line.
- You must not run it on the live tree. The server runs one there.
