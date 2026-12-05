# grok-x-reader

Read an X post and summarize it in Chinese with Grok. Built for one
person's daily habit: reading English posts on X with weak English.

## What it does

```
python3 grok_x_reader.py https://x.com/j4kcdq/status/2129056924033524158
```

1. Fetches the post through X's public syndication endpoint
   (`cdn.syndication.twimg.com/tweet-result`). No login, no API key,
   no cookie. Only the post itself and the post it quotes are read.
2. Sends the text to Grok in one headless call (`grok -p`) and prints
   a Chinese summary: one sentence first, then the key points.
   Names, handles, product names, numbers and links stay in the
   original language.

## Requirements

- Python 3, standard library only. No dependencies to install.
- The Grok Build CLI, logged in: run `grok login` once. The tool
  shells out to `grok -p`; it never sees your credentials.
- `--model` picks the model, for example `--model grok-4.7`. Without
  it the CLI default is used.

## Usage

```sh
# Summarize a post in Chinese
python3 grok_x_reader.py <x-url-or-post-id>

# Only fetch the post, do not call Grok
python3 grok_x_reader.py <x-url-or-post-id> --fetch-only
```

If Grok is not logged in, the tool says so plainly and still prints
the fetched post text and the prompt, so nothing is lost.

## Limits

- The syndication endpoint is unofficial and can break at any time.
- Long-form note tweets come back truncated; the summary says so.
- Replies by others are not included in v1, only the post and its quote.
- A summary is not a word-for-word translation. Grok is told to say
  it does not know rather than invent.
