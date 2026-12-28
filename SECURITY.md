# 安全问题

涉及账号越权、数据泄露或凭据暴露时，请通过 [GitHub 私密漏洞报告](https://github.com/iur33/daybites/security/advisories/new) 联系维护者。请提供受影响的提交、必要的配置条件和使用虚构数据的复现步骤。请勿在公开 Issue 中提交凭据或用户数据。

本地开发服务只监听回环地址。请将密钥和签名文件放在仓库之外，限制账本、备份与共享样本的访问权限。对外部署前请配置 HTTPS 和 DAYBITES_PUBLIC_ORIGIN。
