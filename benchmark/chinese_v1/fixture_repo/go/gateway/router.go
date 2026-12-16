// Package gateway 处理网关路由：把请求分发到上游服务。
package gateway

// Route 表示一条网关路由规则。
type Route struct {
	Pattern  string
	Upstream string
}

// Match 判断路径是否命中该路由。
func (r Route) Match(path string) bool {
	return r.Pattern == path
}
