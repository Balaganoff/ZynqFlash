#include <ifaddrs.h>
#include <netinet/in.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

int main(void)
{
    struct sockaddr_in peer, local;
    socklen_t peer_size = sizeof(peer), local_size = sizeof(local);
    struct ifaddrs *interfaces;
    int allowed = 0;

    if (getpeername(STDIN_FILENO, (struct sockaddr *)&peer, &peer_size) ||
        getsockname(STDIN_FILENO, (struct sockaddr *)&local, &local_size) ||
        peer.sin_family != AF_INET || local.sin_family != AF_INET ||
        getifaddrs(&interfaces))
        return 1;

    for (struct ifaddrs *iface = interfaces; iface; iface = iface->ifa_next) {
        if (strcmp(iface->ifa_name, "eth0") || !iface->ifa_addr ||
            !iface->ifa_netmask || iface->ifa_addr->sa_family != AF_INET)
            continue;
        const struct sockaddr_in *address = (const struct sockaddr_in *)iface->ifa_addr;
        const struct sockaddr_in *netmask = (const struct sockaddr_in *)iface->ifa_netmask;
        if (address->sin_addr.s_addr == local.sin_addr.s_addr &&
            netmask->sin_addr.s_addr &&
            ((peer.sin_addr.s_addr ^ local.sin_addr.s_addr) & netmask->sin_addr.s_addr) == 0) {
            allowed = 1;
            break;
        }
    }
    freeifaddrs(interfaces);
    if (!allowed)
        return 1;

    execl("/usr/sbin/dropbear", "dropbear", "-i", "-R", (char *)0);
    return 1;
}
