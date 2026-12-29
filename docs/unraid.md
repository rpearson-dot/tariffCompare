# Tariff Compare on Unraid

## Install (once)

1. Make the package public: GitHub, rpearson-dot, Packages, tariffcompare, Package settings, Change visibility, Public. (Unraid pulls it without a login.)
2. Put the template where Unraid looks: on the server, `mkdir -p /boot/config/plugins/dockerMan/templates-user && curl -fsSL https://raw.githubusercontent.com/rpearson-dot/tariffCompare/main/unraid/tariffcompare.xml -o /boot/config/plugins/dockerMan/templates-user/my-tariffcompare.xml`
3. Docker tab, Add Container, choose **TariffCompare** from the template list.
4. Set **Access token** to a long random string (`openssl rand -hex 32` in Unraid's terminal makes one). Optionally set the Anthropic key (and a spend cap on it at console.anthropic.com) to switch on reading screenshots.
5. Apply. Open the WebUI, type the token in the box at the top right. To change it later, press **Make a token** there, copy it, and put it in the container's **Access token** and in anything that uses Tariff Compare.

The template runs the container as `nobody` (99:100), read-only, with all capabilities dropped; `/mnt/user/appdata/tariffcompare` holds the database and its backups.

## Update (any time)

Docker tab, **Check for updates**, then **apply update** on TariffCompare. Unraid compares the registry's `:latest` digest with the one you run, pulls the new image, and replaces the container on the same appdata folder. Tariffs are kept: on start the app copies the database to `backups/` (the last five are kept) before it changes its layout, and refuses to start on a database written by a newer version rather than damage it.

The page's Settings tab says when a newer release is out. Turn on Unraid's auto-update (Docker settings, Auto update applications) to have it done weekly.

## Back up

Copy the appdata folder, or use "Download all tariffs" on the Tariffs tab.

## If it will not start

`docker logs TariffCompare`. "TC_API_TOKEN is not set" means the token field is empty. "written by a newer version" means you rolled back an image: run the newer one, or restore a file from `backups/`.
