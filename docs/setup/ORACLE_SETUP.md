# Put GeoPulse on Oracle's free server

This guide was written from Oracle's documentation. It has not been tried on a real Oracle server.

You need about 30 minutes, plus up to an hour in which the server builds the app by itself. Button names can differ slightly, because Oracle changes its pages from time to time.

## Is the free server big enough?

Yes, but it is small. Oracle's free limit is now **2 processor cores and 12 GB memory** (it used to be 4 and 24).

| Part | On the free server |
|---|---|
| Web app, maps, events, search | fine |
| Analyses, predictions, monitoring | fine, one at a time, slower than on a normal server |
| Large areas | works, but a whole country would take very long |
| AI model | fits in memory, but it is slow: expect several minutes for an explanation or answer, and longer for an agent report. This is an estimate until it has run there. |

## Step 1: Create the account

1. Open https://www.oracle.com/cloud/free/ and press **Start for free**.
2. Use your real name and address. Oracle checks a **credit card, or a debit card that works like one**. Prepaid, virtual and PIN-only cards are refused. A small amount can be blocked for a few days and is then released.
3. **Home region:** choose **India West (Mumbai)** or **India South (Hyderabad)**. The free server can only run in this region.
4. Sign up only once. Oracle allows one free account per person.
5. Do not press "Upgrade" unless you want to. Without the upgrade Oracle cannot charge you for servers.

## Step 2: Create the server

1. Menu (top left), **Compute**, **Instances**, **Create instance**. Name: `geopulse`.
2. **Image:** Change image, **Canonical Ubuntu 24.04**.
3. **Shape:** Change shape, **Ampere**, **VM.Standard.A1.Flex**, **2 OCPU, 12 GB memory**. Do not choose more, or the server is switched off when the trial month ends.
4. **Networking:** create a new virtual cloud network with a public subnet, and **assign a public IPv4 address**.
5. **SSH keys:** Generate a key pair for me, **Save private key**. Keep this file safe and never send it to anyone.
6. **Boot volume:** custom size **100 GB**.
7. **Create.** After a minute, copy the **Public IP address**.

*"Out of host capacity"* means that all free servers of the region are taken at the moment. Try another availability domain if there is one, or try again some hours later.

## Step 3: Let visitors in

1. On the page of the server, click the **subnet**, then its **security list**, then **Add ingress rules**.
2. Source CIDR `0.0.0.0/0`, protocol **TCP**, destination port range `80,443`. Save.

## Step 4: Connect to the server

1. Press the **Cloud Shell** button (top right, `>_`). A black window opens in the browser.
2. In its menu choose **Upload**, and upload your private key file.
3. Type these lines. Replace `YOUR_KEY.key` and `1.2.3.4` with your key file and the public IP address:

```bash
chmod 600 YOUR_KEY.key
ssh -i YOUR_KEY.key ubuntu@1.2.3.4
```

Answer `yes` when it asks about the unknown host.

## Step 5: Start it

You are now on the server. Type:

```bash
git clone https://github.com/vaibhav2323-ai/Geopulse.git geopulse && cd geopulse
sudo nohup bash deploy/server_setup.sh > setup.log 2>&1 &
tail -f setup.log
```

The work goes on even if the window closes. At the end it shows the **web address, the name and the password**. Write them down, open the address and sign in. The address looks like `https://1-2-3-4.sslip.io`. With a domain of your own, point it to the public IP first and put it behind `server_setup.sh`.

## If something does not work

| Problem | What to do |
|---|---|
| The address does not open | Check step 3. Then on the server: `sudo docker compose ps` |
| The AI pages say "not ready" | The model is still loading: `sudo docker compose logs --tail 5 llm` |
| Anything else | Copy the last lines of `setup.log` without the password, and ask |

After everything works, remove the password from the log: `rm setup.log`.

Sources: [Oracle, Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Oracle Free Tier FAQ](https://www.oracle.com/in/cloud/free/faq/). Read on 24 December 2026.
