variable "region" {
  description = "AWS region (ca-central-1 keeps the data in Canada)"
  type        = string
  default     = "ca-central-1"
}

variable "alert_email" {
  description = "Where the weekly margin alerts are emailed"
  type        = string
}
