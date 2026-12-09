"""Pagination for the JSON API. Its own module, because DRF loads the default pagination class
while the viewsets are being defined."""

from rest_framework.pagination import PageNumberPagination


class ForgivingPageNumberPagination(PageNumberPagination):
    """10 per page, like My games, and like it a page that isn't a number gives the first page
    and one past the end gives the last, instead of DRF's 404."""

    def paginate_queryset(self, queryset, request, view=None):
        self.request = request
        paginator = self.django_paginator_class(queryset, self.get_page_size(request))
        self.page = paginator.get_page(request.query_params.get(self.page_query_param))
        if paginator.num_pages > 1 and self.template is not None:
            self.display_page_controls = True
        return list(self.page)
