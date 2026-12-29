# Putting the simple web version online

Inkling comes in two versions, made from the same code. The full one runs on your computer. The
web version is a lighter one that fits on a free server, so other people can try it.
This project's own copy is at <https://inkling-0uro.onrender.com>.

| | Full version | Web version |
|---|---|---|
| Runs on | Your computer | [Render](https://render.com/)'s free plan |
| Scans and photos | Yes | No, typed text only |
| Documents and chats | Kept | Forgotten once nobody has used it for about 15 minutes |
| Who sees them | Everyone who can open the app | Only the browser that added them |
| Search model | On your computer | On [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) |
| Right passage among the 4 the model sees | [93.4%](measurements.md) | [91.4%](measurements.md#the-web-version) |
| Largest file | 20 MB | 10 MB, and about 250 pages for each visitor in total |
| Limits on your Groq key | None | 10 requests a day for each visitor, 70 for all of them |

**What visitors should know:** the text of their documents is sent to Cloudflare, and their
questions, with the passages needed to answer them, go to Groq.

## What you need

You enter the keys on Render and nowhere else. Don't put them in this repository.

1. **A Groq key.** Make a separate one for this in the
   [Groq console](https://console.groq.com/keys), so you can delete it without breaking your own
   Inkling. Both keys share the same daily limit.
2. **A Cloudflare token and account ID.** In the
   [Cloudflare dashboard](https://dash.cloudflare.com/), open Workers AI and choose **Use REST
   API**, then **Create a Workers AI API Token**. Copy the token, and the account ID from the
   same page.
3. **A Render account**, connected to GitHub.

## Put it online

1. In the [Render dashboard](https://dashboard.render.com/), choose **New**, then **Blueprint**.
2. Connect this repository. Render reads [`render.yaml`](../render.yaml), which asks for the free
   plan.
3. Fill in the three values it asks for, and choose **Deploy Blueprint**.

Render shows the address when it has finished. Each change to `main` is then put online by
itself.

## Good to know

- **It sleeps.** After 15 minutes without visitors, Render stops it. The next visit takes about a
  minute to load, and starts with no documents. An open tab keeps it awake, for up to an hour in
  the background.
- **Your Groq limit is safe after a sleep.** Inkling's own count for each visitor starts again,
  but Groq reports how much of the day is used with every answer, and Inkling stops visitors at
  70 of the 100. The first request after a sleep goes through before Inkling knows the count.
- **Free limits.** Cloudflare's free plan covers 10,000 "neurons" a day, which is roughly 500
  documents of 20 pages. After that, adding documents and asking stop until the next day.
  Render's free plan has 750 hours a month, shared by all your free services there.
- **To take it offline,** suspend the service on its Settings page in Render.

## Try it on your own computer

Add these to `.env`, then start Inkling as usual:

```
WEB_VERSION=true
CLOUDFLARE_ACCOUNT_ID=your_account_id
CLOUDFLARE_API_TOKEN=your_token
```

Set `WEB_VERSION=false` to go back. Your own documents are hidden while it's on, not deleted.
