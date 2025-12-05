# 智能瞭望数据分析处理系统 开发日志

日期: 2025-12-05

## 初始化
- 使用 `python -m venv venv` 创建虚拟环境
- 安装依赖：Flask、requests、beautifulsoup4

## 架构与设计
- 后端框架：Flask
- 数据库：SQLite（`data.db`），表：`users`、`source_data`
- 登录：`werkzeug.security` 哈希存储密码，默认用户 `admin/admin888`
- 爬虫：请求 `https://www.baidu.com/s?wd=<keyword>`，解析 `h3` 与 `c-abstract`
- 前端：HTML5 + CSS3 + JS，响应式设计，深色科技风

## 路由
- `/login` 登录页面与提交
- `/dashboard` 主页，输入关键字并触发爬虫
- `/data` 数据仓库，支持日期与关键字检索
- `/api/crawl`、`/api/save`、`/api/data` 提供数据接口

## 备注
- 首次请求前自动初始化数据库与管理员账号
- 所有受保护页面需要登录会话

