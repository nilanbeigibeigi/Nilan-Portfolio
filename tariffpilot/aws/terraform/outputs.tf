output "bucket" {
  value = aws_s3_bucket.data.id
}

output "lambda_name" {
  value = aws_lambda_function.weekly.function_name
}

output "test_command" {
  description = "Run the weekly check now instead of waiting for Monday"
  value       = "aws lambda invoke --function-name ${aws_lambda_function.weekly.function_name} --region ${var.region} out.json && cat out.json"
}
