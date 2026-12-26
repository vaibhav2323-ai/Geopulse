# Put GeoPulse on Google Cloud (free trial)

Works from a phone. The first installation takes 20 to 60 minutes, and Google's window does not have to stay open.

## Cost

- The trial gives 300 US dollars of credit for 90 days. The card is not charged unless you press **Activate** or **Upgrade**.
- The server (4 processors, 16 GB memory) uses about 98 dollars of credit a month in Google's region us-central1. Disk and address add roughly 10 (estimate). Running all the time, the credit lasts a little under three months, so switch the server off when nobody uses the site.
- At the end of the trial the server stops, and Google deletes it 30 days later. Make a backup before that (see `DEPLOYMENT_GUIDE.md`).

## Steps

1. Create the account at https://cloud.google.com/free with a normal Google account and a credit card. Never press **Activate** or **Upgrade**.
2. Open https://shell.cloud.google.com and wait for the terminal.
3. Paste this line and press Enter. Press **Authorize** if Google asks.

```bash
git clone https://github.com/vaibhav2323-ai/Geopulse.git geopulse && bash geopulse/deploy/google_cloud.sh
```

At the end it shows the web address, the name and the password. If the window closes, open Cloud Shell again and run `bash geopulse/deploy/google_cloud.sh`; it goes on where it was.

## Later

| Command | Effect |
|---|---|
| `bash geopulse/deploy/google_cloud.sh stop` | server off, data kept; disk and address still use a little credit |
| `bash geopulse/deploy/google_cloud.sh start` | on again, same address |
| `bash geopulse/deploy/google_cloud.sh login` | address, name and password |
| `bash geopulse/deploy/google_cloud.sh status` | state and address |

Sources: [Google Cloud free trial](https://docs.cloud.google.com/free/docs/free-cloud-features), [server price](https://spendark.com/instances/e2-standard-4/). Read on 25 December 2026. The script was tested with a stand-in for Google's command line tool, not yet on a real Google server.
