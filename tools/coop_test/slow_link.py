"""A slow connection between two local games: a UDP relay that holds every packet for `delay_ms` in each direction and,
with `bytes_per_s`, passes no more than that many bytes a second each way.

    link = SlowLink(delay_ms=250)      # 500 ms ping
    link.attach(client)                # the client's next join_udp goes through the relay
    link.delay_ms = 0                  # may change at any time; the packets stay in order
    link.bytes_per_s = 16000           # may change at any time; 0 = no limit
    link.cut = True                    # nothing passes any more; False = the line works again, what came meanwhile is lost
    link.close()

Only a UDP join (new_campaign / bring_up with transport="udp") is relayed.
"""
import collections
import socket
import threading
import time


class SlowLink:
    def __init__(self, delay_ms=0, bytes_per_s=0):
        self.delay_ms = delay_ms
        self.bytes_per_s = bytes_per_s
        self.cut = False
        self.packets = 0            # relayed in both directions: 0 after a join means the relay was not used
        self.to_host, self.to_client = 0, 0     # bytes
        self._open = True
        self._sockets = []

    def attach(self, client):
        send = client._send

        def relayed(obj):
            if obj.get("cmd") == "join_udp":
                obj = dict(obj, port=str(self._relay(int(obj["port"]))))
            return send(obj)
        client._send = relayed

    def close(self):
        self._open = False
        for s in self._sockets:
            s.close()

    def _relay(self, host_port):
        """Open a relay to the host's port and return the port the client dials."""
        front, back = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
        self._sockets += [front, back]
        for s in (front, back):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 << 20)
        # the client also tries the ports next to the one it dials, so the relay stays far away from the host's port
        for off in range(1500, 6000, 37):
            try:
                front.bind(("127.0.0.1", host_port - off))
                break
            except OSError:
                continue
        else:
            raise RuntimeError(f"slow link: no free relay port below the host's port {host_port}")
        back.bind(("127.0.0.1", 0))
        peer = []                   # the client's address, known from its first packet
        to_host, to_client = self._sender(back), self._sender(front)

        def from_client(data, addr):
            peer[:] = [addr]
            self.to_host += len(data)
            to_host(data, ("127.0.0.1", host_port))

        def from_host(data, _addr):
            if peer:
                self.to_client += len(data)
                to_client(data, peer[0])
        self._receiver(front, from_client)
        self._receiver(back, from_host)
        return front.getsockname()[1]

    def _receiver(self, sock, deliver):
        def run():
            while self._open:
                try:
                    data, addr = sock.recvfrom(65535)
                except ConnectionResetError:    # Windows: the other end's port is not open (yet)
                    continue
                except OSError:
                    return
                if self.cut:
                    continue
                self.packets += 1
                deliver(data, addr)
        threading.Thread(target=run, daemon=True).start()

    def _sender(self, sock):
        queue, filled = collections.deque(), threading.Event()

        def run():
            line_free = 0.0         # when the last packet's bytes are through
            while self._open:
                if not queue:
                    filled.wait(0.05)
                    filled.clear()
                    continue
                came, delay, data, addr = queue[0]
                line_free = max(line_free, came) + (len(data) / self.bytes_per_s if self.bytes_per_s else 0.0)
                wait = line_free + delay - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                queue.popleft()
                try:
                    sock.sendto(data, addr)
                except OSError:
                    pass
        threading.Thread(target=run, daemon=True).start()

        def put(data, addr):
            queue.append((time.monotonic(), self.delay_ms / 1000.0, data, addr))
            filled.set()
        return put
