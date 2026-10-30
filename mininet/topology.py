from mininet.topo import Topo


class CongestionTopo(Topo):
    # Two traffic sources, two destinations, and two alternative SDN paths.

    def build(self):
        # Source-side hosts
        h1 = self.addHost('h1', ip='10.0.0.1/24', mac='00:00:00:00:00:01')
        h2 = self.addHost('h2', ip='10.0.0.2/24', mac='00:00:00:00:00:02')
        # Destination-side hosts
        h3 = self.addHost('h3', ip='10.0.0.3/24', mac='00:00:00:00:00:03')
        h4 = self.addHost('h4', ip='10.0.0.4/24', mac='00:00:00:00:00:04')

        s1 = self.addSwitch('s1', dpid='0000000000000001', protocols='OpenFlow13')
        s2 = self.addSwitch('s2', dpid='0000000000000002', protocols='OpenFlow13')
        s3 = self.addSwitch('s3', dpid='0000000000000003', protocols='OpenFlow13')
        s4 = self.addSwitch('s4', dpid='0000000000000004', protocols='OpenFlow13')

        # Keep this link order: it defines the OpenFlow port numbers used by the controller.
        self.addLink(h1, s1)  # s1 port 1
        self.addLink(h2, s1)  # s1 port 2
        self.addLink(s1, s2, bw=2, delay='5ms')  # s1 port 3 / s2 port 1
        self.addLink(s1, s3, bw=10, delay='5ms') # s1 port 4 / s3 port 1
        self.addLink(s2, s4, bw=2, delay='5ms')  # s2 port 2 / s4 port 1
        self.addLink(s3, s4, bw=10, delay='5ms') # s3 port 2 / s4 port 2
        self.addLink(s4, h3)  # s4 port 3
        self.addLink(s4, h4)  # s4 port 4


topos = {'congestion': CongestionTopo}
