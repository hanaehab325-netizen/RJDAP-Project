
#!/bin/bash
set -e

cleanup() {
    for i in 1 2 3 4; do
        ip netns del rjdap-w$i 2>/dev/null || true
    done
    ip netns del rjdap-s 2>/dev/null || true
}

case "$1" in
setup)
    cleanup
    ip netns add rjdap-s
    ip -n rjdap-s link set lo up

    for i in 1 2 3 4; do
        ip netns add rjdap-w$i

        ip link add s$i type veth peer name w$i
        ip link set s$i netns rjdap-s
        ip link set w$i netns rjdap-w$i

        ip -n rjdap-s addr add 10.77.$i.1/30 dev s$i
        ip -n rjdap-w$i addr add 10.77.$i.2/30 dev w$i

        ip -n rjdap-s link set s$i up
        ip -n rjdap-w$i link set w$i up
        ip -n rjdap-w$i link set lo up
    done

    echo "Network setup completed"
    ;;

cleanup)
    cleanup
    echo "Network cleaned"
    ;;

*)
    echo "Use: network.sh setup or cleanup"
    ;;
esac
