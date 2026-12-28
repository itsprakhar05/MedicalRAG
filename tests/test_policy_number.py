from src.ingestion.policy_number import extract_policy_number


def test_extracts_only_an_unambiguous_labelled_policy_number():
    assert extract_policy_number('**Policy No.:** ab/001-02\nUIN: ABC123') == 'AB/001-02'
    assert extract_policy_number('| Policy Number | 00042 |') == '00042'
    assert extract_policy_number('Product code: AB-001') is None
    assert extract_policy_number('Policy Number: 123\nPolicy No: 456') is None
