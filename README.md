# html_list_yt

Turns the list of videos on a YouTube page into JSON Lines: one video a line. One Python file, no dependencies.

```sh
./html_list_yt.py page.html -o list.jsonl                                    # a saved page
./html_list_yt.py 'https://www.youtube.com/playlist?list=...' -o list.jsonl  # an address (quote it: it may hold &)
curl ... | ./html_list_yt.py - > list.jsonl
```

It reads playlists, watch pages with a playlist (`&list=...`), channels and search results.

```json
{"url": "https://www.youtube.com/watch?v=aircAruvnKk", "title": "...", "author": "...", "duration": "18:40", "views": "...", "published": "...", "thumbnail": "https://..."}
```

YouTube sends at most the first 100 videos of a playlist with its page. For a longer one, open it in a browser, scroll to its
end and save the page ("complete"): the rows added by the browser are read too. When videos are missing, it says so on stderr.
It depends on how YouTube builds its pages, and has to follow when that changes.

## With gophertube

`gophertube --list FILE` browses such a file in place of search results. The option is in the branch
[`list-file`](https://github.com/Crux-xurC/GopherTube/tree/list-file) of a fork of [GopherTube](https://github.com/KrishnaSSH/GopherTube).

```sh
gophertube --list <(./html_list_yt.py 'https://www.youtube.com/playlist?list=...')
```

## With witness

`work_html_list_yt.json` is a work for witness: make the list, look it over, open it in gophertube. It mirrors `list.jsonl`
(what was made last) and `examples/neural_networks.jsonl` (an example to try it with) as tables. Add the file's path to `works`
in `~/.config/witness/applications.json`, or open it directly:

```sh
witness tui work_html_list_yt.json
```

## License

[MIT](LICENSE)
