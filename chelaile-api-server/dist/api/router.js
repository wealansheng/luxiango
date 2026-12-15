function splitPath(pathname) {
    return pathname.split("/").filter((segment) => segment.length > 0);
}
export class Router {
    routes = [];
    add(method, path, handler) {
        this.routes.push({
            method: method.toUpperCase(),
            segments: splitPath(path),
            handler,
        });
    }
    get(path, handler) {
        this.add("GET", path, handler);
    }
    match(method, pathname) {
        const target = splitPath(pathname);
        let pathMatched = false;
        for (const route of this.routes) {
            if (route.segments.length !== target.length)
                continue;
            const params = {};
            let ok = true;
            for (let i = 0; i < route.segments.length; i++) {
                const routeSegment = route.segments[i];
                if (routeSegment.startsWith(":")) {
                    params[routeSegment.slice(1)] = decodeURIComponent(target[i]);
                }
                else if (routeSegment !== target[i]) {
                    ok = false;
                    break;
                }
            }
            if (!ok)
                continue;
            pathMatched = true;
            if (route.method === method.toUpperCase()) {
                return { type: "matched", handler: route.handler, params };
            }
        }
        return pathMatched ? { type: "method_not_allowed" } : { type: "not_found" };
    }
}
//# sourceMappingURL=router.js.map