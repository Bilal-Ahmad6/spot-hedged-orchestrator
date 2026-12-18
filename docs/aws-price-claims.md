# AWS price claims used by the report (local only)

Same format as docs/research/claims.md; kept here because only the report uses them.
Re-check before submission.

| # | Claim | Source | Used in |
|---|---|---|---|
| C18 | Amazon EKS costs **$0.10 per cluster-hour** in standard support (first 14 months of a version) and **$0.60** in extended support (next 12 months). Checked 2026-11-29. | [EKS pricing](https://aws.amazon.com/eks/pricing/) | A2 §3.1, §7.4 (upgrade trigger), economics |
| C19 | NAT gateway (us-east-1): **$0.045/hour** and **$0.045/GB** processed. Checked 2026-11-29. | [VPC pricing](https://aws.amazon.com/vpc/pricing/) | A2 economics (churn image pulls) |
| C20 | Internet data transfer out: **$0.09/GB** for the first 10 TB/month; cross-AZ **$0.01/GB** each direction. Checked 2026-11-29 via AWS VPC/VPN pricing pages and an AWS networking blog; confirm on the EC2 pricing page before submission. | [VPC pricing](https://aws.amazon.com/vpc/pricing/), [AWS blog](https://aws.amazon.com/blogs/networking-and-content-delivery/exploring-data-transfer-costs-for-classic-and-application-load-balancers/) | A2 economics (egress) |
| C21 | Application Load Balancer: **$0.0225/hour** plus **$0.008 per LCU-hour**. Checked 2026-11-29. | [ELB pricing](https://aws.amazon.com/elasticloadbalancing/pricing/) | A2 economics |
| C22 | EBS gp3 **$0.08/GB-month** (us-east-1). Checked 2026-11-29. | [EBS general purpose](https://aws.amazon.com/ebs/general-purpose/) | A2 economics (node roots, Prometheus) |
| C23 | S3 Standard **$0.023/GB-month** for the first 50 TB (us-east-1). Checked 2026-11-29. | [S3 pricing](https://aws.amazon.com/s3/pricing/) | A2 economics (exports) |
