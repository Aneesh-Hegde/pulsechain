import heapq
import itertools
from collections import deque


class FifoQueue:
    def __init__(self):
        self.q = deque()

    def push(self, tx):
        self.q.append(tx)

    def pop_n(self, n, now):
        k = min(n, len(self.q))
        return [self.q.popleft() for _ in range(k)]

    def oldest_arrival(self):
        return self.q[0].t_arr if self.q else None

    def __len__(self):
        return len(self.q)


class AgingPriorityQueue:
    def __init__(self, eta):
        self.eta, self.h, self.c = eta, [], itertools.count()
        self.by_age, self.gone = [], set()

    def push(self, tx):
        n = next(self.c)
        heapq.heappush(self.h, (-(tx.wu - self.eta * tx.t_arr), n, tx))
        heapq.heappush(self.by_age, (tx.t_arr, n))

    def priority(self, tx, now):
        return tx.wu + self.eta * (now - tx.t_arr)

    def pop_n(self, n, now):
        out = []
        for _ in range(min(n, len(self.h))):
            _, k, tx = heapq.heappop(self.h)
            self.gone.add(k)
            out.append(tx)
        return out

    def oldest_arrival(self):
        while self.by_age and self.by_age[0][1] in self.gone:
            self.gone.discard(heapq.heappop(self.by_age)[1])
        return self.by_age[0][0] if self.by_age else None

    def __len__(self):
        return len(self.h)
