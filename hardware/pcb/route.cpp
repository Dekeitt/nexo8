// Routes a two-layer grid with ground and 3.3 V planes inside. Every net is drawn even over
// others, at a price that grows until no two share a place. Used by layout.py.
//   in:  B width height step clearance via | P net sides x y w h round | T net sides x0 y0 x1 y1 width | N net width plane done top | G ground
//   out: S net x0 y0 x1 y1 layer width | V net x y. Its exit code is the number of open or crossed nets.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <queue>
#include <string>
#include <vector>
using namespace std;
struct Item { int net, sides; double x0, y0, x1, y1, w, h; bool round, track; int part = -1; };
struct Net { double width = 0.15; bool plane = false, done = false, top = false; vector<int> items; };
struct Step { int node, layer, cls; };        // cls 3 is a via
struct Wire { vector<vector<Step>> paths; vector<int> stamp[4]; vector<int> vias; bool open = false; };
double W, H, S, CLR, VIA; int NX, NY, N;
const double WIDTHS[3] = {0.15, 0.3, 0.5};
double radius(int c) { return c == 3 ? VIA / 2 : WIDTHS[c] / 2; }
vector<Item> items; vector<Net> nets; vector<Wire> wires;
vector<int> owner[4][2]; vector<unsigned short> used[4][2]; vector<float> past[2]; vector<char> nohole; vector<int> mark; int stamp_id = 0;

double away(const Item& t, double x, double y) {      // from a point to the copper of an item
    if (t.track) {
        double dx = t.x1 - t.x0, dy = t.y1 - t.y0, l = dx * dx + dy * dy, k = l ? max(0., min(1., ((x - t.x0) * dx + (y - t.y0) * dy) / l)) : 0;
        return hypot(x - t.x0 - k * dx, y - t.y0 - k * dy) - t.w / 2; }
    double r = t.round ? min(t.w, t.h) / 2 : 0, dx = fabs(x - t.x0) - t.w / 2 + r, dy = fabs(y - t.y0) - t.h / 2 + r;
    return (dx > 0 || dy > 0 ? hypot(max(dx, 0.), max(dy, 0.)) : max(dx, dy)) - r; }
template <class G> void near(const Item& t, double reach, G act) {
    double a = (t.track ? t.w / 2 : t.w / 2) + reach, b = (t.track ? t.w / 2 : t.h / 2) + reach;
    int i0 = max(0, int((min(t.x0, t.x1) - a) / S)), i1 = min(NX - 1, int((max(t.x0, t.x1) + a) / S) + 1), j0 = max(0, int((min(t.y0, t.y1) - b) / S)), j1 = min(NY - 1, int((max(t.y0, t.y1) + b) / S) + 1);
    for (int j = j0; j <= j1; j++) for (int i = i0; i <= i1; i++) if (away(t, i * S, j * S) < reach - 1e-6) act(j * NX + i); }
bool fits(int net, int c, int l, int n) { int o = owner[c][l][n]; return o == -2 || o == net; }
// The width a net gets at a place: its own where it fits, or the narrow one among fine pins.
int cls(int net, int l, int n) { int c = nets[net].width > .45 ? 2 : nets[net].width > .25; if (fits(net, c, l, n)) return c; return fits(net, 0, l, n) ? 0 : -1; }

void lift(int net) { Wire& w = wires[net]; for (int c = 0; c < 4; c++) { for (int k : w.stamp[c]) used[c][k / N][k % N]--; w.stamp[c].clear(); } w.paths.clear(); w.vias.clear(); w.open = false; }
void press(int net) {
    Wire& w = wires[net];
    for (int c = 0; c < 4; c++) { stamp_id++;
        auto disc = [&](int n, int l, double r) { double q = r + CLR + radius(c); int k = q / S + 1, x = n % NX, y = n / NX;
            for (int j = max(0, y - k); j <= min(NY - 1, y + k); j++) for (int i = max(0, x - k); i <= min(NX - 1, x + k); i++)
                if (hypot(i - x, j - y) * S < q - 1e-6) { int m = l * N + j * NX + i; if (mark[m] != stamp_id) { mark[m] = stamp_id; w.stamp[c].push_back(m); used[c][l][j * NX + i]++; } } };
        for (auto& p : w.paths) for (auto& s : p) if (s.cls == 3) { disc(s.node, 0, VIA / 2); disc(s.node, 1, VIA / 2); } else disc(s.node, s.layer, radius(s.cls)); } }

vector<float> dist; vector<int> from, seen, goal, tree; int visit = 0;
int crossed(int net, vector<int>* where = nullptr) { int k = 0;
    for (auto& p : wires[net].paths) for (auto& s : p) for (int l = 0; l < 2; l++) if ((s.cls == 3 || l == s.layer) && used[s.cls][l][s.node] > 1) { k++; if (where) where->push_back(l * N + s.node); }
    return k; }

void draw(int net, double price) {
    Net& me = nets[net]; Wire& w = wires[net]; lift(net);
    vector<int> parts; for (int i : me.items) if (find(parts.begin(), parts.end(), items[i].part) == parts.end()) parts.push_back(items[i].part);
    static vector<int> hole; hole.assign(N, 0);       // the net's own holes keep apart too
    auto nodes = [&](int part, auto act) { for (int i : me.items) if (items[i].part == part) near(items[i], 0.02, [&](int n) { for (int l = 0; l < 2; l++) if (items[i].sides >> l & 1 && away(items[i], n % NX * S, n / NX * S) <= -0.03) act(l * N + n); }); };
    vector<char> joined(parts.size(), 0); fill(tree.begin(), tree.end(), 0);
    if (!me.plane) { joined[0] = 1; nodes(parts[0], [&](int m) { tree[m] = 1; }); }
    else for (size_t k = 0; k < parts.size(); k++) { bool in = false; for (int i : me.items) in |= items[i].part == parts[k] && items[i].sides == 3; if (in) { joined[k] = 1; nodes(parts[k], [&](int m) { tree[m] = 1; }); } }
    while (true) {
        int left = -1; for (size_t k = 0; k < parts.size(); k++) if (!joined[k]) { left = k; break; }
        if (left < 0) break;
        // A plane net leaves each pad for the nearest hole; the others grow a tree.
        visit++; priority_queue<pair<float, int>, vector<pair<float, int>>, greater<>> open; vector<array<double, 4>> aim; fill(goal.begin(), goal.end(), -1);
        auto start = [&](int m) { if (seen[m] != visit) { seen[m] = visit; dist[m] = 0; from[m] = -1; open.push({0.f, m}); } };
        if (me.plane) nodes(parts[left], start);
        else { for (size_t k = 0; k < parts.size(); k++) if (!joined[k]) { nodes(parts[k], [&](int m) { goal[m] = k; }); for (int i : me.items) if (items[i].part == parts[k]) { auto& t = items[i]; aim.push_back({min(t.x0, t.x1) - t.w / 2, min(t.y0, t.y1) - t.h / 2, max(t.x0, t.x1) + t.w / 2, max(t.y0, t.y1) + t.h / 2}); } }
            for (int m = 0; m < 2 * N; m++) if (tree[m]) start(m); }
        auto guess = [&](int m) { if (me.plane) return 0.f; double x = m % N % NX * S, y = m % N / NX * S, b = 1e9; for (auto& a : aim) { double dx = max({a[0] - x, x - a[2], 0.}), dy = max({a[1] - y, y - a[3], 0.}); b = min(b, max(dx, dy) + .414 * min(dx, dy)); } return float(b / S * .999); };
        auto toll = [&](int c, int l, int n) { return (1 + past[l][n]) * (1 + price * used[c][l][n]); };
        int end = -1; bool down = false;
        while (!open.empty()) {
            auto [f, m] = open.top(); open.pop(); int l = m / N, n = m % N; bool stale = f > dist[m] + guess(m) + 1e-2; 
            if (m >= 2 * N) { end = m - 2 * N; down = true; break; }
            if (stale) continue;
            if (goal[m] >= 0 || (me.plane && tree[m])) { end = m; break; }
            bool drill = !me.top && !nohole[n] && !hole[n] && fits(net, 3, 0, n) && fits(net, 3, 1, n) && n % NX && n / NX;
            double vcost = drill ? 14 * (toll(3, 0, n) + toll(3, 1, n)) / 2 : 0;
            if (me.plane && drill && seen[2 * N] != visit) { open.push({float(dist[m] + vcost), m + 2 * N}); }
            auto go = [&](int m2, float d) { if (seen[m2] != visit || d < dist[m2] - 1e-4) { seen[m2] = visit; dist[m2] = d; from[m2] = m; open.push({d + guess(m2), m2}); } };
            if (drill && !me.plane) go((1 - l) * N + n, dist[m] + vcost);
            int x = n % NX, y = n / NX;
            for (int dy = -1; dy <= 1; dy++) for (int dx = -1; dx <= 1; dx++) if (dx || dy) { int i = x + dx, j = y + dy; if (i < 0 || j < 0 || i >= NX || j >= NY) continue;
                int k = j * NX + i, c = cls(net, l, k); if (c < 0) continue;
                double thin = radius(c) * 2 < me.width - .01 ? 2.5 : 1; go(l * N + k, dist[m] + (dx && dy ? 1.4142f : 1.f) * thin * toll(c, l, k)); }
        }
        if (end < 0) { w.open = true; for (int i : me.items) if (items[i].part == parts[left]) fprintf(stderr, "net %d: no way out of %.2f %.2f\n", net, items[i].x0, items[i].y0); joined[left] = 1; continue; }
        vector<Step> p; int m = end;
        if (down) { p.push_back({end % N, 0, 3}); }
        for (; m >= 0; m = from[m]) { int l = m / N, n = m % N; if (!p.empty() && p.back().cls != 3 && p.back().layer != l) p.push_back({n, l, 3}); int c = cls(net, l, n); p.push_back({n, l, c < 0 ? 0 : c}); }
        for (auto& s : p) { if (s.cls == 3) { w.vias.push_back(s.node); int k = .5 / S + 1; for (int j = -k; j <= k; j++) for (int i = -k; i <= k; i++) { int x = s.node % NX + i, y = s.node / NX + j; if (x >= 0 && y >= 0 && x < NX && y < NY && hypot(i, j) * S < .5 - 1e-6) hole[y * NX + x] = 1; } tree[s.node] = tree[N + s.node] = 1; } else tree[s.layer * N + s.node] = 1; }
        int k = me.plane ? left : goal[end]; joined[k] = 1; nodes(parts[k], [&](int q) { tree[q] = 1; }); w.paths.push_back(p);
    }
    press(net);
}

int main() {
    int ground = -1; char k; while (scanf(" %c", &k) == 1) {
        if (k == 'B') { if (scanf("%lf %lf %lf %lf %lf", &W, &H, &S, &CLR, &VIA) != 5) return 200; NX = lround(W / S) + 1; NY = lround(H / S) + 1; N = NX * NY; }
        if (k == 'P') { Item t{}; int r; if (scanf("%d %d %lf %lf %lf %lf %d", &t.net, &t.sides, &t.x0, &t.y0, &t.w, &t.h, &r) != 7) return 200; t.x1 = t.x0; t.y1 = t.y0; t.round = r; items.push_back(t); }
        if (k == 'T') { Item t{}; if (scanf("%d %d %lf %lf %lf %lf %lf", &t.net, &t.sides, &t.x0, &t.y0, &t.x1, &t.y1, &t.w) != 7) return 200; t.h = t.w; t.track = true; items.push_back(t); }
        if (k == 'N') { int i, p, d, t; double w; if (scanf("%d %lf %d %d %d", &i, &w, &p, &d, &t) != 5) return 200; if (int(nets.size()) <= i) nets.resize(i + 1); nets[i].width = w; nets[i].plane = p; nets[i].done = d; nets[i].top = t; }
        if (k == 'G' && scanf("%d", &ground) != 1) return 200;
    }
    wires.resize(nets.size()); nohole.assign(N, 0); mark.assign(2 * N, 0); tree.assign(2 * N, 0); goal.assign(2 * N, -1); dist.assign(2 * N, 0); from.assign(2 * N, -1); seen.assign(2 * N + 1, 0);
    for (int l = 0; l < 2; l++) { past[l].assign(N, 0); for (int c = 0; c < 4; c++) { owner[c][l].assign(N, -2); used[c][l].assign(N, 0); double e = .3 + radius(c); for (int n = 0; n < N; n++) { double x = n % NX * S, y = n / NX * S; if (x < e || y < e || x > W - e || y > H - e) owner[c][l][n] = -3; } } }
    for (auto& t : items) { for (int c = 0; c < 4; c++) for (int l = 0; l < 2; l++) if (t.sides >> l & 1) near(t, CLR + radius(c), [&](int n) { int& o = owner[c][l][n]; o = o == -2 && t.net >= 0 ? t.net : o == t.net ? o : -3; });
        near(t, t.sides == 3 ? .3 : VIA / 2, [&](int n) { nohole[n] = 1; }); }
    // Items of a net that already touch are one part.
    for (size_t i = 0; i < items.size(); i++) { items[i].part = i; if (items[i].net >= 0) nets[items[i].net].items.push_back(i); }
    for (auto& net : nets) for (bool more = true; more;) { more = false; for (int i : net.items) for (int j : net.items) if (items[i].part < items[j].part && items[i].sides & items[j].sides) {
        auto touch = [&](const Item& a, const Item& b) { return a.track ? away(b, a.x0, a.y0) < a.w / 2 || away(b, a.x1, a.y1) < a.w / 2 : away(b, a.x0, a.y0) < 0; };
        if (touch(items[i], items[j]) || touch(items[j], items[i])) { int old = items[j].part; for (int q : net.items) if (items[q].part == old) items[q].part = items[i].part; more = true; } } }
    vector<int> order; for (size_t i = 0; i < nets.size(); i++) if (!nets[i].done && nets[i].items.size() > 1) order.push_back(i);
    auto span = [&](int i) { double a = 1e9, b = -1e9, c = 1e9, d = -1e9; for (int k : nets[i].items) { a = min(a, items[k].x0); b = max(b, items[k].x0); c = min(c, items[k].y0); d = max(d, items[k].y0); } return b - a + d - c; };
    sort(order.begin(), order.end(), [&](int a, int b) { return span(a) < span(b); });
    int bad = 0; double price = .5;
    for (int turn = 0; turn < 120; turn++) {
        vector<int> todo; for (int i : order) if (!turn || crossed(i)) todo.push_back(i);
        if (turn && todo.empty()) break;
        for (int i : todo) draw(i, price);
        int total = 0; bad = 0; for (int i : order) { vector<int> at; int c = crossed(i, &at); total += c; bad += c > 0; for (int m : at) past[m / N][m % N] += .3; }
        price = min(price * 1.3, 60.);
        if (turn % 10 == 0 || !bad) fprintf(stderr, "turn %d: %zu nets drawn, %d crossed in %d places\n", turn, todo.size(), bad, total);
        if (!bad) break; }
    for (int i : order) { bad += wires[i].open; if (wires[i].open) fprintf(stderr, "open net %d\n", i);
        for (auto& p : wires[i].paths) { for (size_t a = 0; a + 1 < p.size();) {
                if (p[a].cls == 3 || p[a + 1].cls == 3 || p[a].layer != p[a + 1].layer) { a++; continue; }
                double w = min(radius(p[a].cls), radius(p[a + 1].cls)); int d = p[a + 1].node - p[a].node; size_t b = a + 1;
                while (b + 1 < p.size() && p[b + 1].cls != 3 && p[b + 1].layer == p[b].layer && p[b + 1].node - p[b].node == d && min(radius(p[b].cls), radius(p[b + 1].cls)) == w) b++;
                printf("S %d %.4f %.4f %.4f %.4f %d %.4f\n", i, p[a].node % NX * S, p[a].node / NX * S, p[b].node % NX * S, p[b].node / NX * S, p[a].layer, 2 * w); a = b; }
        }
        for (int v : wires[i].vias) printf("V %d %.4f %.4f\n", i, v % NX * S, v / NX * S); }
    // Holes that tie the ground of both faces to its plane, one in each square of 4 mm that has room.
    int side = lround(4 / S), count = 0;
    for (int y = 0; y + side < NY; y += side) for (int x = 0; x + side < NX; x += side) { int best = -1, far = 1 << 30;
        for (int j = y; j < y + side; j++) for (int i = x; i < x + side; i++) { int n = j * NX + i, d = abs(2 * (i - x) - side) + abs(2 * (j - y) - side);
            if (d < far && !nohole[n] && !used[3][0][n] && !used[3][1][n] && fits(ground, 3, 0, n) && fits(ground, 3, 1, n)) { far = d; best = n; } }
        if (best >= 0) { count++; printf("V %d %.4f %.4f\n", ground, best % NX * S, best / NX * S); wires.push_back({}); wires.back().paths = {{{best, 0, 3}}}; press(wires.size() - 1); } }
    fprintf(stderr, "%d holes for the ground\n", count);
    return min(bad, 100);
}
