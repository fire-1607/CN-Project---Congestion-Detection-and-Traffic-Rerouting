from mininet.topo import Topo


class CongestionTopo(Topo):
    def build(self):
        h1 = self.addHost(
            'h1',
            ip='10.0.0.1/24',
            mac='00:00:00:00:00:01'
        )
        h2 = self.addHost(
            'h2',
            ip='10.0.0.2/24',
            mac='00:00:00:00:00:02'
        )

        s1 = self.addSwitch(
            's1', dpid='0000000000000001',
            protocols='OpenFlow13'
        )
        s2 = self.addSwitch(
            's2', dpid='0000000000000002',
            protocols='OpenFlow13'
        )
        s3 = self.addSwitch(
            's3', dpid='0000000000000003',
            protocols='OpenFlow13'
        )
        s4 = self.addSwitch(
            's4', dpid='0000000000000004',
            protocols='OpenFlow13'
        )

        self.addLink(h1, s1)

        # Primary path: 2 Mbps
        self.addLink(s1, s2, bw=2, delay='5ms')
        self.addLink(s2, s4, bw=2, delay='5ms')

        # Backup path: 10 Mbps
        self.addLink(s1, s3, bw=10, delay='5ms')
        self.addLink(s3, s4, bw=10, delay='5ms')

        self.addLink(s4, h2)


topos = {'congestion': CongestionTopo}
