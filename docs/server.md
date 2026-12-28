# Put Inkling on a server

This puts Inkling online for other people, with https and a separate space for each visitor.
It was written for a free [Oracle Cloud](https://www.oracle.com/cloud/free/) server, and any
Ubuntu server with 2 cores and 4 GB of memory should do.

You also need a [Groq API key](https://console.groq.com/keys), and a web address you control,
such as `inkling.example.com`.

## 1. Make the server

In Oracle's console, create an instance (its name for a server) in your home region with:

| Setting | Choose |
|---|---|
| Image | Canonical Ubuntu 24.04 |
| Shape | Ampere, `VM.Standard.A1.Flex`, 2 OCPUs and 4 GB of memory |
| Network | A new virtual cloud network and public subnet, with a public IPv4 address |
| SSH keys | Generate a key pair, and save the private key. You can't download it again |
| Boot volume | 100 GB |

The [free limits](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
are 2 OCPUs, 12 GB of memory and 200 GB of disk in total. Oracle can take back a free server
that is idle for a week, which means using less than 20% of its processor, network and memory.
Inkling uses about 1 GB of memory even when nobody is there. That is more than 20% of 4 GB,
but not of 12 GB, so don't make the server larger than it needs to be.

## 2. Let visitors in

In the subnet's default security list, add two ingress rules with source `0.0.0.0/0` and
protocol TCP: one for destination port 80 and one for 443. Don't open 7860.

## 3. Point the address at it

Where you manage your domain, add an `A` record from the address to the server's public IP. On
Cloudflare, set it to "DNS only". Otherwise all visitors seem to come from Cloudflare and share
one daily limit.

## 4. Start Inkling

Connect from your computer with `ssh -i your-key ubuntu@the-public-ip`, then run:

```bash
git clone https://github.com/rohanbxo/inkling.git
cd inkling
bash server/setup.sh
```

It installs Docker, asks for the web address and your Groq key, and starts everything. The key
is saved in `.env` on the server, where only your user can read it.

## Looking after it

Run these in the `inkling` folder.

| To | Run |
|---|---|
| Update to the newest version | `git pull`, then `bash server/setup.sh` |
| See what it's doing | `sudo docker compose logs -f studyson` |
| Stop it | `sudo docker compose down` |
| Change a limit or the key | Edit `.env`, then `bash server/setup.sh` |

Documents and chats are kept in Docker volumes, so updating or stopping it leaves them alone.
`sudo docker compose down -v` deletes them.
